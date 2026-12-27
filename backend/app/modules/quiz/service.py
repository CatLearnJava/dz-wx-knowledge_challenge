"""出题服务：同步出题主链路与异步出题任务编排。"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.common.content_filter import check_content
from app.common.exceptions import (
    ContentFilterError,
    KnowledgeBaseError,
    QuizGenerationError,
)
from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.session import AsyncSessionLocal
from app.llm.errors import LLMProviderError, LLMProviderResponseParseError
from app.modules.quiz import repository, task_repository
from app.modules.quiz.llm import generate_quiz
from app.modules.quiz.llm_output_schemas import QuizOutput
from app.modules.quiz.schemas import (
    QuizGenerateRequest,
    QuizGenerateResponse,
    QuizTaskCreateResponse,
    QuizTaskStatusResponse,
)
from app.modules.quiz.web_search import fetch_search_context

logger = get_logger(__name__)

# 后台异步任务引用集合：持有强引用防止 asyncio.create_task 创建的任务被 GC 回收
_background_tasks: set[asyncio.Task] = set()

_STALE_TASK_ERROR_MESSAGE = "服务重启导致任务中断，请重试"
_QUIZ_TASK_TIMEOUT_ERROR_MESSAGE = "出题任务超时，请稍后重试"
_QUIZ_TASK_GENERIC_ERROR_MESSAGE = "题库生成失败，请稍后重试"

# 出题任务进行中的阶段提示（进程内状态，供轮询接口返回给前端按钮展示）
_TASK_PENDING_PROGRESS_MESSAGE = "AI 正在准备出题任务"
_SEARCH_PROGRESS_MESSAGE = "AI 正在联网搜索题目"
_GENERATE_PROGRESS_MESSAGE = "AI 正在生成题目"
_LLM_RETRY_PROGRESS_MESSAGE = "模型出题响应异常，正在重试"

_task_progress: dict[str, str] = {}


def _set_task_progress(task_id: str, message: str) -> None:
    _task_progress[task_id] = message


def _clear_task_progress(task_id: str) -> None:
    _task_progress.pop(task_id, None)


def _validate_quiz_request(req: QuizGenerateRequest) -> None:
    """请求前置校验：内容过滤与 doc_id 拒绝（同步/异步共用，失败不建任务）。"""
    if not check_content(req.user_input):
        raise ContentFilterError("输入内容包含不当内容，请修改后重试")

    # T02 不做知识库/RAG：doc_id 非空时显式拒绝，避免静默忽略误导调用方
    if req.doc_id is not None:
        raise KnowledgeBaseError("知识库出题功能暂未开放，请稍后重试")


async def _generate_quiz_with_retry(
    *,
    user_input: str,
    question_count: int,
    difficulty: str,
    search_context: str,
    on_retry: Callable[[], None] | None = None,
) -> QuizOutput:
    """调用出题 LLM；结构化解析失败时仅重试一次。

    重试策略：
    - 仅对 ``LLMProviderResponseParseError``（模型返回空/无法解析的结构化结果）重试；
      网络超时、鉴权、限流等错误不在这里重试，避免放大故障；
    - 有联网搜索资料时，重试降级为 ``search_context=""``（不带资料重新出题）；
      无资料时按原参数重试一次；
    - 最多重试一次，二次失败由调用方按原逻辑转业务失败。
    """
    try:
        return await generate_quiz(
            user_input=user_input,
            question_count=question_count,
            difficulty=difficulty,
            search_context=search_context,
        )
    except LLMProviderResponseParseError as exc:
        logger.warning(
            "出题 LLM 结构化输出解析失败，仅重试一次：search_context_chars=%s message=%s",
            len(search_context),
            exc.message,
        )
        if on_retry is not None:
            on_retry()
        fallback_context = "" if search_context else search_context
        return await generate_quiz(
            user_input=user_input,
            question_count=question_count,
            difficulty=difficulty,
            search_context=fallback_context,
        )


async def handle_quiz_generate(
    session: AsyncSession,
    req: QuizGenerateRequest,
    user_id: int | None = None,
) -> QuizGenerateResponse:
    """同步出题：内容过滤 → doc_id 校验 → 联网搜索(可降级) → 调 LLM → 可选落库 → 统一响应。"""
    _validate_quiz_request(req)

    # 联网搜索内部已做开关/超时/异常降级，失败时返回空串，不阻断出题
    search_context = await fetch_search_context(req.user_input)
    logger.info(
        "同步出题参考资料获取完成：search_context_chars=%s", len(search_context)
    )

    try:
        quiz_output = await _generate_quiz_with_retry(
            user_input=req.user_input,
            question_count=req.question_count,
            difficulty=req.difficulty,
            search_context=search_context,
        )
    except LLMProviderError as exc:
        # 仅记录安全文案；raw_error 细节由 app.llm.errors 统一写日志，不透传给前端
        logger.error(
            "出题 LLM 调用失败：provider=%s, message=%s", exc.provider, exc.message
        )
        raise QuizGenerationError(f"题库生成失败：{exc.message}") from exc
    except Exception as exc:
        logger.error("出题 LLM 调用失败：%s", exc)
        raise QuizGenerationError(f"题库生成失败：{exc}") from exc

    quiz_id = f"quiz_{uuid.uuid4().hex[:12]}"

    # 本片不做题目配图：image_notice 恒为 None（generate_images=true 也不生图、不报错）
    image_notice = None

    # 仅登录态落库；落库失败保持源语义：记录日志但不影响出题响应
    if user_id is not None:
        try:
            await repository.save_quiz_session(
                session,
                quiz_id=quiz_id,
                user_id=user_id,
                title=quiz_output.title,
                summary=quiz_output.summary,
                user_input=req.user_input,
                questions_json=[q.model_dump() for q in quiz_output.questions],
            )
        except Exception as exc:
            await session.rollback()
            logger.error("闯关会话落库失败：quiz_id=%s, error=%s", quiz_id, exc)

    return QuizGenerateResponse(
        quiz_id=quiz_id,
        title=quiz_output.title,
        summary=quiz_output.summary,
        questions=quiz_output.questions,
        image_notice=image_notice,
    )


# ---- 异步任务模式（规避微信小程序长请求被掐断） ----


async def create_quiz_task(
    session: AsyncSession,
    req: QuizGenerateRequest,
    user_id: int | None = None,
) -> QuizTaskCreateResponse:
    """创建异步出题任务：前置校验 → 写入 quiz_tasks(pending) → 启动后台协程 → 立即返回 task_id。"""
    _validate_quiz_request(req)

    task_id = f"task_{uuid.uuid4().hex[:12]}"
    await task_repository.create_task(
        session,
        task_id=task_id,
        user_id=user_id,
        user_input=req.user_input,
        question_count=req.question_count,
        difficulty=req.difficulty,
    )
    _set_task_progress(task_id, _TASK_PENDING_PROGRESS_MESSAGE)

    task = asyncio.create_task(_run_quiz_task(task_id, req, user_id))
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)
    logger.info(
        "异步出题任务已创建：task_id=%s, user_id=%s, question_count=%s, difficulty=%s",
        task_id,
        user_id,
        req.question_count,
        req.difficulty,
    )
    return QuizTaskCreateResponse(task_id=task_id)


async def get_quiz_task_status(
    session: AsyncSession,
    task_id: str,
) -> QuizTaskStatusResponse:
    """轮询查询异步出题任务状态；任务不存在按原项目语义抛 QuizGenerationError。"""
    task = await task_repository.get_task(session, task_id)
    if task is None:
        raise QuizGenerationError("任务不存在")

    result: QuizGenerateResponse | None = None
    if task.status == "completed" and task.result_json:
        try:
            result = QuizGenerateResponse.model_validate(task.result_json)
        except Exception as exc:
            logger.error(
                "异步出题任务结果反序列化失败：task_id=%s, error=%s", task_id, exc
            )
            result = None

    progress_message = (
        _task_progress.get(task.task_id)
        if task.status in ("pending", "running")
        else None
    )
    return QuizTaskStatusResponse(
        task_id=task.task_id,
        status=task.status,
        result=result,
        error_message=task.error_message,
        progress_message=progress_message,
    )


async def _fail_quiz_task(
    task_id: str,
    message: str,
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> None:
    """在独立会话中把任务置为 failed（失败兜底，不再向外抛异常）。"""
    _clear_task_progress(task_id)
    factory = session_factory or AsyncSessionLocal
    try:
        async with factory() as session:
            await task_repository.update_task_status(
                session,
                task_id,
                status="failed",
                error_message=message[:500],
            )
    except Exception as exc:
        logger.error(
            "异步出题任务失败状态写入异常：task_id=%s, error=%s", task_id, exc
        )


async def _execute_quiz_task(
    task_id: str,
    req: QuizGenerateRequest,
    user_id: int | None,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """后台任务主体：running → 搜索(可降级) → 出题 → 可选落库 → completed。"""
    logger.info("异步出题任务开始执行：task_id=%s, user_id=%s", task_id, user_id)
    async with session_factory() as session:
        await task_repository.update_task_status(session, task_id, status="running")

    # 搜索与 LLM 阶段不占用数据库连接：每次落库使用独立短生命周期会话
    search_degraded_message: str | None = None

    def on_search_degraded(message: str) -> None:
        nonlocal search_degraded_message
        search_degraded_message = message
        _set_task_progress(task_id, message)

    _set_task_progress(task_id, _SEARCH_PROGRESS_MESSAGE)
    search_context = await fetch_search_context(
        req.user_input, on_degraded=on_search_degraded
    )
    if search_degraded_message is None:
        _set_task_progress(task_id, _GENERATE_PROGRESS_MESSAGE)
    logger.info(
        "异步出题任务参考资料获取完成：task_id=%s, search_context_chars=%s",
        task_id,
        len(search_context),
    )

    try:
        quiz_output = await _generate_quiz_with_retry(
            user_input=req.user_input,
            question_count=req.question_count,
            difficulty=req.difficulty,
            search_context=search_context,
            on_retry=lambda: _set_task_progress(
                task_id, _LLM_RETRY_PROGRESS_MESSAGE
            ),
        )
    except LLMProviderError as exc:
        logger.error(
            "异步出题 LLM 调用失败：task_id=%s, provider=%s, message=%s",
            task_id,
            exc.provider,
            exc.message,
        )
        raise QuizGenerationError(f"题库生成失败：{exc.message}") from exc
    except QuizGenerationError:
        raise
    except Exception as exc:
        logger.error(
            "异步出题 LLM 调用失败：task_id=%s, error=%s", task_id, exc
        )
        raise QuizGenerationError(_QUIZ_TASK_GENERIC_ERROR_MESSAGE) from exc

    quiz_id = f"quiz_{uuid.uuid4().hex[:12]}"
    image_notice = None
    result = QuizGenerateResponse(
        quiz_id=quiz_id,
        title=quiz_output.title,
        summary=quiz_output.summary,
        questions=quiz_output.questions,
        image_notice=image_notice,
    )

    async with session_factory() as session:
        if user_id is not None:
            try:
                await repository.save_quiz_session(
                    session,
                    quiz_id=quiz_id,
                    user_id=user_id,
                    title=quiz_output.title,
                    summary=quiz_output.summary,
                    user_input=req.user_input,
                    questions_json=[q.model_dump() for q in quiz_output.questions],
                )
            except Exception as exc:
                await session.rollback()
                logger.error(
                    "异步出题会话落库失败：task_id=%s, quiz_id=%s, error=%s",
                    task_id,
                    quiz_id,
                    exc,
                )
        await task_repository.update_task_status(
            session,
            task_id,
            status="completed",
            result_json=result.model_dump(),
        )
        _clear_task_progress(task_id)
    logger.info(
        "异步出题任务完成：task_id=%s, quiz_id=%s", task_id, quiz_id
    )


async def _run_quiz_task(
    task_id: str,
    req: QuizGenerateRequest,
    user_id: int | None,
) -> None:
    """后台任务入口：整体超时保护 + 异常安全落库 failed（不泄露内部细节）。"""
    settings = get_settings()
    try:
        await asyncio.wait_for(
            _execute_quiz_task(task_id, req, user_id, AsyncSessionLocal),
            timeout=settings.quiz_task_timeout_seconds,
        )
    except asyncio.TimeoutError:
        logger.error(
            "异步出题任务超时：task_id=%s, timeout=%ss",
            task_id,
            settings.quiz_task_timeout_seconds,
        )
        await _fail_quiz_task(task_id, _QUIZ_TASK_TIMEOUT_ERROR_MESSAGE)
    except QuizGenerationError as exc:
        logger.error(
            "异步出题任务失败：task_id=%s, message=%s", task_id, exc.message
        )
        await _fail_quiz_task(task_id, exc.message)
    except Exception as exc:
        logger.error(
            "异步出题任务失败：task_id=%s, error_type=%s, error=%s",
            task_id,
            type(exc).__name__,
            exc,
        )
        await _fail_quiz_task(task_id, _QUIZ_TASK_GENERIC_ERROR_MESSAGE)
    finally:
        _clear_task_progress(task_id)


async def recover_stale_quiz_tasks() -> int:
    """启动时回收上一个进程遗留的 pending/running 任务为 failed。

    何时调用：FastAPI lifespan startup；进程内任务在进程退出后不可能继续完成。
    """
    try:
        async with AsyncSessionLocal() as session:
            count = await task_repository.fail_stale_tasks(
                session, error_message=_STALE_TASK_ERROR_MESSAGE
            )
    except Exception as exc:
        # 回收失败不阻断应用启动
        logger.error("启动回收遗留异步出题任务失败：%s", exc)
        return 0

    if count:
        logger.warning("启动已回收遗留异步出题任务：count=%s", count)
    return count

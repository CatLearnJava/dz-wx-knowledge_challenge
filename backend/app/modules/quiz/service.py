"""出题服务：同步出题主链路编排。"""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.common.content_filter import check_content
from app.common.exceptions import (
    ContentFilterError,
    KnowledgeBaseError,
    QuizGenerationError,
)
from app.common.llm_errors import LLMProviderError
from app.core.logging import get_logger
from app.modules.quiz import repository
from app.modules.quiz.llm import generate_quiz
from app.modules.quiz.schemas import QuizGenerateRequest, QuizGenerateResponse

logger = get_logger(__name__)


async def handle_quiz_generate(
    session: AsyncSession,
    req: QuizGenerateRequest,
    user_id: int | None = None,
) -> QuizGenerateResponse:
    """同步出题：内容过滤 → doc_id 校验 → 调 LLM → 可选落库 → 统一响应。"""
    if not check_content(req.user_input):
        raise ContentFilterError("输入内容包含不当内容，请修改后重试")

    # T02 不做知识库/RAG：doc_id 非空时显式拒绝，避免静默忽略误导调用方
    if req.doc_id is not None:
        raise KnowledgeBaseError("知识库出题功能暂未开放，请稍后重试")

    try:
        quiz_output = await generate_quiz(
            user_input=req.user_input,
            question_count=req.question_count,
            difficulty=req.difficulty,
        )
    except LLMProviderError as exc:
        # 仅记录安全文案；raw_error 细节由 llm_errors 统一写日志，不透传给前端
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

"""题目配图生成服务（T16）。

负责：
1. 根据题目内容构建生图 Prompt；
2. 调用阿里云百炼 qwen-image-3.5 模型同步生成图片（多题并发、信号量限流）；
3. 下载生成的临时图片并上传至腾讯云 COS，得到永久可访问 URL；
4. 应用「每人每天生图次数」限额（image_generation_logs）。

生图失败（单张或全部）不应影响出题主流程，因此对外入口
``generate_images_for_quiz`` 永远不会抛出异常。
"""

from __future__ import annotations

import asyncio
import uuid

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.session import AsyncSessionLocal
from app.modules.image import repository as image_repository
from app.modules.quiz.schemas import Question
from app.modules.storage.cos import upload_bytes
from app.prompts.service import prompt_service

logger = get_logger(__name__)

IMAGE_DOWNLOAD_TIMEOUT = 30.0


def _derive_image_base_url(dashscope_base_url: str) -> str:
    """从 OpenAI 兼容模式的 dashscope_base_url 派生原生 DashScope API 地址。

    例如 https://xxx.cn-beijing.maas.aliyuncs.com/compatible-mode/v1
    -> https://xxx.cn-beijing.maas.aliyuncs.com/api/v1
    """
    if dashscope_base_url.endswith("/compatible-mode/v1"):
        return dashscope_base_url[: -len("/compatible-mode/v1")] + "/api/v1"
    return dashscope_base_url


def build_image_prompt(question: Question) -> str:
    """根据题目内容构建生图 Prompt（模板由 Prompt 工厂统一管理并支持版本化）。"""
    messages = prompt_service.render_by_prompt_id(
        "image_generate",
        {
            "knowledge_point": question.knowledge_point,
            "stem": question.stem,
        },
    )
    return "\n".join(str(message.content) for message in messages)


def _call_image_model_sync(prompt: str) -> str:
    """同步调用 DashScope 千问-文生图模型，返回图片临时 URL（阻塞调用，需在线程中运行）。"""
    import dashscope
    from dashscope import MultiModalConversation

    settings = get_settings()

    base_url = settings.dashscope_image_base_url or _derive_image_base_url(
        settings.dashscope_base_url
    )
    if base_url:
        dashscope.base_http_api_url = base_url

    response = MultiModalConversation.call(
        api_key=settings.dashscope_image_api_key or settings.dashscope_api_key,
        model=settings.dashscope_image_model,
        messages=[{"role": "user", "content": [{"text": prompt}]}],
        result_format="message",
        size=settings.image_gen_size,
        watermark=False,
        prompt_extend=True,
    )

    if response.status_code != 200:
        raise RuntimeError(f"生图失败：{response.code} {response.message}")

    return response.output.choices[0].message.content[0]["image"]


async def _download_image(url: str) -> bytes:
    async with httpx.AsyncClient(timeout=IMAGE_DOWNLOAD_TIMEOUT) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        return resp.content


async def generate_image_for_question(question: Question, quiz_id: str) -> str | None:
    """为单道题目生成配图并上传至 COS，返回永久 URL；任何失败都返回 None（不抛异常）。"""
    try:
        prompt = build_image_prompt(question)
        temp_url = await asyncio.to_thread(_call_image_model_sync, prompt)
        image_bytes = await _download_image(temp_url)

        settings = get_settings()
        key = (
            f"{settings.cos_upload_prefix}{quiz_id}/"
            f"{question.id}_{uuid.uuid4().hex[:8]}.png"
        )
        return await upload_bytes(image_bytes, key, content_type="image/png")
    except Exception as exc:
        logger.warning(
            "题目配图生成失败：question_id=%s quiz_id=%s error=%s",
            question.id,
            quiz_id,
            exc,
        )
        return None


async def _count_today_usage(
    user_id: int,
    session_factory: async_sessionmaker[AsyncSession],
) -> int:
    """短生命周期会话查询当日已用额度；查询失败按 0 处理（不阻断出题）。"""
    try:
        async with session_factory() as session:
            return await image_repository.get_today_usage_count(session, user_id)
    except Exception as exc:
        logger.warning("生图额度查询失败：user_id=%s error=%s", user_id, exc)
        return 0


async def _log_usage(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    user_id: int,
    quiz_id: str,
    question_id: str,
    image_url: str,
) -> None:
    """短生命周期会话写入生图流水；写入失败仅记录日志。"""
    try:
        async with session_factory() as session:
            await image_repository.log_image_generation(
                session,
                user_id=user_id,
                quiz_id=quiz_id,
                question_id=question_id,
                image_url=image_url,
            )
    except Exception as exc:
        logger.warning(
            "生图流水写入失败：user_id=%s quiz_id=%s question_id=%s error=%s",
            user_id,
            quiz_id,
            question_id,
            exc,
        )


async def generate_images_for_quiz(
    questions: list[Question],
    user_id: int | None,
    quiz_id: str,
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> tuple[dict[str, str], str | None, list[str]]:
    """为一批题目并发生成配图，返回 (question_id -> image_url 映射, 提示信息, 生图失败的题目 id 列表)。

    该函数不会抛出异常：任何内部错误都会被吞掉并转化为提示信息或直接忽略配图。
    配额查询与流水写入各自使用短生命周期会话，生图等待阶段不占用数据库连接。
    """
    settings = get_settings()

    if user_id is None:
        return {}, "登录后才能使用生成图片功能，本次出题未生成配图", []

    factory = session_factory or AsyncSessionLocal
    used = await _count_today_usage(user_id, factory)
    remaining = max(0, settings.image_gen_daily_limit - used)

    if remaining <= 0:
        return (
            {},
            f"今日生成图片次数已用完（{settings.image_gen_daily_limit} 张/天），"
            "本次出题未生成配图",
            [],
        )

    target_questions = questions[:remaining]
    notice: str | None = None
    if len(target_questions) < len(questions):
        notice = (
            f"今日生图额度剩余 {remaining} 张，已为前 {len(target_questions)} 题生成配图，"
            "其余题目未配图"
        )

    semaphore = asyncio.Semaphore(settings.image_gen_max_concurrency)

    async def _run(question: Question) -> tuple[str, str | None]:
        async with semaphore:
            url = await generate_image_for_question(question, quiz_id)
            return question.id, url

    results = await asyncio.gather(*(_run(q) for q in target_questions))

    image_map: dict[str, str] = {}
    failed_ids: list[str] = []
    for question_id, url in results:
        if not url:
            failed_ids.append(question_id)
            continue
        image_map[question_id] = url
        await _log_usage(
            factory,
            user_id=user_id,
            quiz_id=quiz_id,
            question_id=question_id,
            image_url=url,
        )

    return image_map, notice, failed_ids

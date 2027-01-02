"""image_generation_logs 数据访问层（每日生图次数限制）。

遵循路线 B：返回 ORM 实体，不手工拼 dict；写操作在函数内 commit。
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ImageGenerationLog


async def get_today_usage_count(session: AsyncSession, user_id: int) -> int:
    """统计用户当天（数据库当前日期）已成功生成的图片数量。"""
    stmt = (
        select(func.count())
        .select_from(ImageGenerationLog)
        .where(
            ImageGenerationLog.user_id == user_id,
            ImageGenerationLog.created_at >= func.date_trunc("day", func.now()),
        )
    )
    return int((await session.execute(stmt)).scalar_one())


async def log_image_generation(
    session: AsyncSession,
    *,
    user_id: int,
    quiz_id: str | None,
    question_id: str | None,
    image_url: str,
) -> ImageGenerationLog:
    """记录一次成功的生图并落库，返回 ORM 实体。"""
    log = ImageGenerationLog(
        user_id=user_id,
        quiz_id=quiz_id,
        question_id=question_id,
        image_url=image_url,
    )
    session.add(log)
    await session.flush()
    await session.commit()
    return log

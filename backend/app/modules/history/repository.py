"""闯关历史数据访问层。

遵循路线 B：返回 ORM 实体，不手工拼 dict；仅查询已生成报告的完成局
（同时存在 answer_records 与 reports），并且严格按 user_id 隔离。
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AnswerRecord as AnswerRecordModel
from app.db.models import QuizSession, Report


async def list_completed_quizzes(
    session: AsyncSession,
    *,
    user_id: int,
    page: int,
    page_size: int,
) -> tuple[list[tuple[QuizSession, AnswerRecordModel]], int]:
    """分页查询当前用户已完成且已生成报告的闯关会话，返回 (rows, total)。"""
    count_stmt = (
        select(func.count())
        .select_from(QuizSession)
        .join(AnswerRecordModel, AnswerRecordModel.quiz_id == QuizSession.quiz_id)
        .join(Report, Report.quiz_id == QuizSession.quiz_id)
        .where(
            QuizSession.user_id == user_id,
            AnswerRecordModel.user_id == user_id,
            Report.user_id == user_id,
        )
    )
    total = (await session.execute(count_stmt)).scalar_one()

    offset = (page - 1) * page_size
    list_stmt = (
        select(QuizSession, AnswerRecordModel)
        .join(AnswerRecordModel, AnswerRecordModel.quiz_id == QuizSession.quiz_id)
        .join(Report, Report.quiz_id == QuizSession.quiz_id)
        .where(
            QuizSession.user_id == user_id,
            AnswerRecordModel.user_id == user_id,
            Report.user_id == user_id,
        )
        .order_by(QuizSession.created_at.desc(), QuizSession.id.desc())
        .limit(page_size)
        .offset(offset)
    )
    result = await session.execute(list_stmt)
    rows = [(row[0], row[1]) for row in result.all()]
    return rows, int(total)


async def get_completed_quiz_detail(
    session: AsyncSession,
    *,
    quiz_id: str,
    user_id: int,
) -> tuple[QuizSession, AnswerRecordModel, Report] | None:
    """查询当前用户某次已完成闯关的完整详情，查无/非本人/未完成返回 None。"""
    stmt = (
        select(QuizSession, AnswerRecordModel, Report)
        .join(AnswerRecordModel, AnswerRecordModel.quiz_id == QuizSession.quiz_id)
        .join(Report, Report.quiz_id == QuizSession.quiz_id)
        .where(
            QuizSession.quiz_id == quiz_id,
            QuizSession.user_id == user_id,
            AnswerRecordModel.user_id == user_id,
            Report.user_id == user_id,
        )
    )
    row = (await session.execute(stmt)).first()
    if row is None:
        return None
    return row[0], row[1], row[2]

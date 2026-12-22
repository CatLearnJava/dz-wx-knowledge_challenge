"""报告模块数据访问层。

遵循路线 B：返回 ORM 实体，不手工拼 dict；写操作在函数内 commit。
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AnswerRecord as AnswerRecordModel
from app.db.models import Report


async def save_answer_record(
    session: AsyncSession,
    *,
    quiz_id: str,
    user_id: int | None,
    records_json: list[dict],
    total_questions: int,
    correct_count: int,
    accuracy: int | float,
) -> AnswerRecordModel:
    """保存一次闯关的答题记录并落库，返回 AnswerRecord ORM 实体。"""
    answer_record = AnswerRecordModel(
        quiz_id=quiz_id,
        user_id=user_id,
        records_json=records_json,
        total_questions=total_questions,
        correct_count=correct_count,
        accuracy=accuracy,
    )
    session.add(answer_record)
    await session.flush()
    await session.commit()
    return answer_record


async def save_report(
    session: AsyncSession,
    *,
    quiz_id: str,
    user_id: int | None,
    report_json: dict,
) -> Report:
    """保存一次 AI 复盘报告并落库，返回 Report ORM 实体。"""
    report = Report(
        quiz_id=quiz_id,
        user_id=user_id,
        report_json=report_json,
    )
    session.add(report)
    await session.flush()
    await session.commit()
    return report

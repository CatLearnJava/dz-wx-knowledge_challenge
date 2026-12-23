"""报告模块数据访问层。

遵循路线 B：返回 ORM 实体，不手工拼 dict。
历史写入链路（T12）改为：同一事务内幂等写入 answer_records、reports 与 XP，
由统一函数 commit/rollback，避免部分落库与并发重复结算。
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AnswerRecord as AnswerRecordModel
from app.db.models import QuizSession, Report
from app.modules.user import repository as user_repository


async def find_report_for_user(
    session: AsyncSession,
    *,
    quiz_id: str,
    user_id: int,
) -> Report | None:
    """查询当前用户某个 quiz_id 已落库的完成报告；不匹配归属时返回 None。"""
    result = await session.execute(
        select(Report).where(
            Report.quiz_id == quiz_id,
            Report.user_id == user_id,
        )
    )
    return result.scalar_one_or_none()


async def persist_report_atomic(
    session: AsyncSession,
    *,
    quiz_id: str,
    user_id: int,
    records_json: list[dict],
    total_questions: int,
    correct_count: int,
    accuracy: int | float,
    report_json: dict,
    xp_gain: int,
) -> tuple[bool, Report | None]:
    """单事务幂等保存报告与答题记录并结算 XP。

    返回 ``(是否首次写入报告, 当前用户已存在的报告)``：
    - 当前用户拥有该 quiz_sessions 且首次写入：插入答题记录与报告并加一次 XP，返回 ``(True, None)``；
    - 并发/历史已存在报告：不重复加 XP，返回 ``(False, 已存在的本人报告)``；
    - 会话不存在或不属于当前用户：不做任何写入并返回 ``(False, None)``。

    任一步异常由本函数统一 rollback 后继续抛出，由 service 记录日志并保持报告响应。
    """
    try:
        owned_session_id = await session.scalar(
            select(QuizSession.id).where(
                QuizSession.quiz_id == quiz_id,
                QuizSession.user_id == user_id,
            )
        )
        if owned_session_id is None:
            # 尚未写入任何数据，结束只读事务即可
            await session.commit()
            return False, None

        # 幂等写入答题记录：同一 quiz_id 已被并发/历史写入时忽略冲突
        await session.execute(
            pg_insert(AnswerRecordModel)
            .values(
                quiz_id=quiz_id,
                user_id=user_id,
                records_json=records_json,
                total_questions=total_questions,
                correct_count=correct_count,
                accuracy=accuracy,
            )
            .on_conflict_do_nothing(index_elements=["quiz_id"])
        )

        # 只有真正插入报告（首次完成或补齐历史缺失报告）才结算 XP
        inserted_report_id = (
            await session.execute(
                pg_insert(Report)
                .values(
                    quiz_id=quiz_id,
                    user_id=user_id,
                    report_json=report_json,
                )
                .on_conflict_do_nothing(index_elements=["quiz_id"])
                .returning(Report.id)
            )
        ).scalar_one_or_none()

        if inserted_report_id is not None:
            await user_repository.add_user_xp_pending(session, user_id, xp_gain)
            await session.commit()
            return True, None

        existing = await find_report_for_user(
            session, quiz_id=quiz_id, user_id=user_id
        )
        await session.commit()
        return False, existing
    except Exception:
        await session.rollback()
        raise

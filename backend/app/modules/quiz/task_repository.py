"""异步出题任务（quiz_tasks）数据访问层。

遵循路线 B：返回 ORM 实体，不手工拼 dict；写操作在函数内 commit；
状态更新使用按 task_id 的单条原子 UPDATE。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import QuizTask

_STALE_TASK_STATUSES = ("pending", "running")
# 异步任务创建事务级全局咨询锁 key：串行化「复用判断 + 上限检查 + 插入」
_TASK_CREATION_LOCK_KEY = 741592831


async def acquire_task_creation_lock(session: AsyncSession) -> None:
    """获取创建任务的 PostgreSQL 事务级咨询锁。

    何时调用：创建异步出题任务前，配合当前 session 事务使用；
    锁在当前事务 commit/rollback 时自动释放。
    """
    await session.execute(
        text("SELECT pg_advisory_xact_lock(:lock_key)"),
        {"lock_key": _TASK_CREATION_LOCK_KEY},
    )


async def create_task(
    session: AsyncSession,
    *,
    task_id: str,
    user_id: int | None,
    user_input: str,
    question_count: int,
    difficulty: str,
    doc_id: str | None = None,
    use_web_search: bool = False,
    generate_images: bool = False,
    idempotency_key: str | None = None,
) -> QuizTask:
    """新增一条 pending 状态的异步出题任务并落库，返回 ORM 实体。"""
    task = QuizTask(
        task_id=task_id,
        user_id=user_id,
        user_input=user_input,
        question_count=question_count,
        difficulty=difficulty,
        doc_id=doc_id,
        use_web_search=bool(use_web_search),
        generate_images=bool(generate_images),
        status="pending",
        idempotency_key=idempotency_key,
    )
    session.add(task)
    await session.flush()
    await session.commit()
    return task


async def find_by_idempotency_key(
    session: AsyncSession,
    *,
    user_id: int,
    idempotency_key: str,
) -> QuizTask | None:
    """按登录用户 + 幂等键查询任务（唯一约束保证同作用域最多一条）。"""
    result = await session.execute(
        select(QuizTask)
        .where(
            QuizTask.user_id == user_id,
            QuizTask.idempotency_key == idempotency_key,
        )
        .order_by(QuizTask.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def find_active_duplicate(
    session: AsyncSession,
    *,
    user_id: int,
    user_input: str,
    question_count: int,
    difficulty: str,
    doc_id: str | None = None,
    use_web_search: bool = False,
    generate_images: bool = False,
) -> QuizTask | None:
    """查找同一登录用户进行中且参数完全相同的异步出题任务。"""
    result = await session.execute(
        select(QuizTask)
        .where(
            QuizTask.user_id == user_id,
            QuizTask.status.in_(_STALE_TASK_STATUSES),
            QuizTask.user_input == user_input,
            QuizTask.question_count == question_count,
            QuizTask.difficulty == difficulty,
            QuizTask.doc_id == doc_id,
            QuizTask.use_web_search == bool(use_web_search),
            QuizTask.generate_images == bool(generate_images),
        )
        .order_by(QuizTask.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def count_active_tasks(
    session: AsyncSession,
    *,
    user_id: int | None = None,
) -> int:
    """统计进行中的异步出题任务数量；user_id 为空时统计全局。"""
    stmt = (
        select(func.count())
        .select_from(QuizTask)
        .where(QuizTask.status.in_(_STALE_TASK_STATUSES))
    )
    if user_id is not None:
        stmt = stmt.where(QuizTask.user_id == user_id)
    return int((await session.execute(stmt)).scalar_one())


async def get_task(session: AsyncSession, task_id: str) -> QuizTask | None:
    """按 task_id 查询异步出题任务。"""
    result = await session.execute(
        select(QuizTask).where(QuizTask.task_id == task_id)
    )
    return result.scalar_one_or_none()


async def update_task_status(
    session: AsyncSession,
    task_id: str,
    *,
    status: str,
    result_json: dict[str, Any] | None = None,
    error_message: str | None = None,
) -> QuizTask | None:
    """按 task_id 原子更新任务状态并落库，返回更新后的 ORM 实体（不存在返回 None）。"""
    values: dict[str, Any] = {"status": status}
    if result_json is not None:
        values["result_json"] = result_json
    if error_message is not None:
        values["error_message"] = error_message

    await session.execute(
        update(QuizTask)
        .where(QuizTask.task_id == task_id)
        .values(**values)
        .execution_options(synchronize_session=False)
    )
    await session.commit()
    return await get_task(session, task_id)


async def fail_stale_tasks(session: AsyncSession, *, error_message: str) -> int:
    """把遗留的 pending/running 任务批量置为 failed，返回受影响行数。

    何时调用：服务启动时回收上一个进程遗留的进程内异步任务。
    """
    result = await session.execute(
        update(QuizTask)
        .where(QuizTask.status.in_(_STALE_TASK_STATUSES))
        .values(status="failed", error_message=error_message[:500])
        .execution_options(synchronize_session=False)
    )
    await session.commit()
    return int(result.rowcount or 0)

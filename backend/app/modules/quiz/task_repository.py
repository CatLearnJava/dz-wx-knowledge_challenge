"""异步出题任务（quiz_tasks）数据访问层。

遵循路线 B：返回 ORM 实体，不手工拼 dict；写操作在函数内 commit；
状态更新使用按 task_id 的单条原子 UPDATE。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import QuizTask

_STALE_TASK_STATUSES = ("pending", "running")


async def create_task(
    session: AsyncSession,
    *,
    task_id: str,
    user_id: int | None,
    user_input: str,
    question_count: int,
    difficulty: str,
) -> QuizTask:
    """新增一条 pending 状态的异步出题任务并落库，返回 ORM 实体。"""
    task = QuizTask(
        task_id=task_id,
        user_id=user_id,
        user_input=user_input,
        question_count=question_count,
        difficulty=difficulty,
        status="pending",
    )
    session.add(task)
    await session.flush()
    await session.commit()
    return task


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

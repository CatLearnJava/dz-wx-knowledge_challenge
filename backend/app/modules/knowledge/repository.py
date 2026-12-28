"""kb_documents 数据访问层。

遵循路线 B：返回 ORM 实体；写操作在函数内部 commit；
查询默认排除已过期文档（expires_at <= now()）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import KbDocument

_STALE_PROCESSING_ERROR_MESSAGE = "服务重启导致文档解析中断，请重新上传"


async def acquire_upload_lock(session: AsyncSession, *, user_id: int) -> None:
    """获取按用户维度的 PostgreSQL 事务级咨询锁，串行化上限检查与文档插入。"""
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext('kb_upload:' || :user_id))"),
        {"user_id": str(user_id)},
    )


async def count_documents(session: AsyncSession, *, user_id: int) -> int:
    """统计用户未过期文档数量。"""
    stmt = (
        select(func.count())
        .select_from(KbDocument)
        .where(
            KbDocument.user_id == user_id,
            KbDocument.expires_at > func.now(),
        )
    )
    return int((await session.execute(stmt)).scalar_one())


async def create_document(
    session: AsyncSession,
    *,
    doc_id: str,
    user_id: int,
    file_name: str,
    file_type: str,
    file_size: int,
    file_path: str,
    expires_at: datetime,
) -> KbDocument:
    """新增 processing 状态的知识库文档并落库，返回 ORM 实体。"""
    doc = KbDocument(
        doc_id=doc_id,
        user_id=user_id,
        file_name=file_name,
        file_type=file_type,
        file_size=file_size,
        status="processing",
        chunk_count=0,
        file_path=file_path,
        expires_at=expires_at,
    )
    session.add(doc)
    await session.flush()
    await session.commit()
    return doc


async def list_documents(
    session: AsyncSession, *, user_id: int
) -> list[KbDocument]:
    """按创建时间倒序返回用户未过期文档。"""
    stmt = (
        select(KbDocument)
        .where(
            KbDocument.user_id == user_id,
            KbDocument.expires_at > func.now(),
        )
        .order_by(KbDocument.created_at.desc(), KbDocument.id.desc())
    )
    return list((await session.execute(stmt)).scalars().all())


async def get_document(
    session: AsyncSession, *, user_id: int, doc_id: str
) -> KbDocument | None:
    """查询用户未过期文档（归属校验 + 过期过滤）。"""
    stmt = (
        select(KbDocument)
        .where(
            KbDocument.user_id == user_id,
            KbDocument.doc_id == doc_id,
            KbDocument.expires_at > func.now(),
        )
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def update_document_status(
    session: AsyncSession,
    doc_id: str,
    *,
    status: str,
    chunk_count: int | None = None,
    error_message: str | None = None,
) -> KbDocument | None:
    """按 doc_id 更新文档处理状态并落库，返回更新后的 ORM 实体。"""
    values: dict[str, Any] = {"status": status}
    if chunk_count is not None:
        values["chunk_count"] = chunk_count
    if error_message is not None:
        values["error_message"] = error_message

    await session.execute(
        update(KbDocument)
        .where(KbDocument.doc_id == doc_id)
        .values(**values)
        .execution_options(synchronize_session=False)
    )
    await session.commit()
    result = await session.execute(
        select(KbDocument).where(KbDocument.doc_id == doc_id).limit(1)
    )
    return result.scalar_one_or_none()


async def list_expired_documents(
    session: AsyncSession, *, limit: int = 100
) -> list[KbDocument]:
    """列出已过期文档（按过期时间升序，供周期清理任务分批处理）。"""
    stmt = (
        select(KbDocument)
        .where(KbDocument.expires_at <= func.now())
        .order_by(KbDocument.expires_at.asc())
        .limit(limit)
    )
    return list((await session.execute(stmt)).scalars().all())


async def delete_document_row(
    session: AsyncSession, *, doc_id: str, user_id: int | None = None
) -> int:
    """删除 kb_documents 记录并落库，返回受影响行数。"""
    stmt = delete(KbDocument).where(KbDocument.doc_id == doc_id)
    if user_id is not None:
        stmt = stmt.where(KbDocument.user_id == user_id)
    result = await session.execute(stmt)
    await session.commit()
    return int(result.rowcount or 0)


async def fail_stale_processing_documents(
    session: AsyncSession, *, error_message: str = _STALE_PROCESSING_ERROR_MESSAGE
) -> int:
    """启动时把上一个进程遗留的 processing 文档批量置为 failed。"""
    result = await session.execute(
        update(KbDocument)
        .where(KbDocument.status == "processing")
        .values(status="failed", error_message=error_message[:500])
        .execution_options(synchronize_session=False)
    )
    await session.commit()
    return int(result.rowcount or 0)

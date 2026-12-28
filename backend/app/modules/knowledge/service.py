"""知识库文档业务服务：上传、解析向量化、列表/状态、删除与过期清理。"""

from __future__ import annotations

import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.exceptions import KnowledgeBaseError
from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.models import KbDocument
from app.db.session import AsyncSessionLocal
from app.modules.knowledge import repository, vector_store
from app.modules.knowledge.parser import (
    EMPTY_CONTENT_ERROR_MESSAGE,
    SUPPORTED_EXTENSIONS,
    get_extension,
    parse_and_split_document,
)
from app.modules.knowledge.schemas import (
    KnowledgeDocumentItem,
    KnowledgeListResponse,
    KnowledgeStatusResponse,
    KnowledgeUploadResponse,
)

logger = get_logger(__name__)

_READ_CHUNK_SIZE = 1024 * 1024
_STALE_PROCESSING_ERROR_MESSAGE = "服务重启导致文档解析中断，请重新上传"
_GENERIC_PROCESSING_ERROR_MESSAGE = "文档解析失败，请稍后重试或重新上传"
_DOC_NOT_FOUND_MESSAGE = "文档不存在"
_DOC_EXPIRED_MESSAGE = "文档不存在或已过期，请重新上传"

# 后台文档处理任务强引用集合（防 asyncio.create_task 任务被 GC 回收）
_kb_background_tasks: set[asyncio.Task] = set()


def _safe_file_name(filename: str | None) -> str:
    """仅保留文件名本身，去除路径/控制字符，防路径穿越与超长。"""
    raw = (filename or "").replace("\\", "/").split("/")[-1].strip()
    cleaned = "".join(ch for ch in raw if ch.isprintable())
    return (cleaned or "unknown")[:255]


def _resolve_doc_file_path(doc: KbDocument) -> Path | None:
    """根据 kb_documents.file_path 解析本地绝对路径，并校验仍在允许目录内。"""
    settings = get_settings()
    base = settings.kb_upload_path.resolve()
    relative = (doc.file_path or "").strip()
    if not relative:
        relative = f"{doc.user_id}/{doc.doc_id}.{doc.file_type}"
    candidate = Path(relative)
    absolute = candidate if candidate.is_absolute() else base / candidate
    try:
        resolved = absolute.resolve()
        if os.path.commonpath([str(base), str(resolved)]) != str(base):
            return None
    except (ValueError, OSError):
        return None
    return resolved


async def _remove_file_quietly(doc: KbDocument) -> None:
    file_path = _resolve_doc_file_path(doc)
    if file_path is None:
        logger.warning("文档本地路径非法，跳过文件删除：doc_id=%s", doc.doc_id)
        return
    try:
        exists = await asyncio.to_thread(file_path.exists)
        if exists:
            await asyncio.to_thread(file_path.unlink)
    except Exception as exc:
        logger.warning(
            "知识库文档文件删除失败：doc_id=%s error=%s",
            doc.doc_id,
            str(exc)[:200],
        )


async def handle_upload(
    session: AsyncSession,
    *,
    user_id: int,
    filename: str | None,
    upload_file: UploadFile,
) -> KnowledgeUploadResponse:
    """校验并流式保存上传文件，落库 processing 后异步解析向量化。"""
    settings = get_settings()
    safe_name = _safe_file_name(filename)
    file_type = get_extension(safe_name)
    if file_type not in SUPPORTED_EXTENSIONS:
        raise KnowledgeBaseError(
            f"不支持的文件格式：{file_type or '未知'}，仅支持 PDF/Word/Markdown/文本文件"
        )

    max_size_bytes = settings.kb_max_file_size_mb * 1024 * 1024
    user_dir = settings.kb_upload_path / str(user_id)
    await asyncio.to_thread(user_dir.mkdir, parents=True, exist_ok=True)

    doc_id = f"doc_{uuid.uuid4().hex[:12]}"
    temp_path = user_dir / f".{doc_id}.{file_type}.part"
    target_path = user_dir / f"{doc_id}.{file_type}"

    total_size = 0
    try:
        try:
            with open(temp_path, "wb") as writer:
                while True:
                    chunk = await upload_file.read(_READ_CHUNK_SIZE)
                    if not chunk:
                        break
                    total_size += len(chunk)
                    if total_size > max_size_bytes:
                        raise KnowledgeBaseError(
                            f"文件大小超过限制（最大 {settings.kb_max_file_size_mb}MB）"
                        )
                    writer.write(chunk)
        except KnowledgeBaseError:
            await asyncio.to_thread(temp_path.unlink, missing_ok=True)
            raise
        except Exception:
            await asyncio.to_thread(temp_path.unlink, missing_ok=True)
            raise

        if total_size == 0:
            await asyncio.to_thread(temp_path.unlink, missing_ok=True)
            raise KnowledgeBaseError("文件内容为空，请重新选择文件")
    finally:
        try:
            await upload_file.close()
        except Exception:
            pass

    try:
        await repository.acquire_upload_lock(session, user_id=user_id)
        existing_count = await repository.count_documents(session, user_id=user_id)
        if existing_count >= settings.kb_max_documents_per_user:
            await session.rollback()
            await asyncio.to_thread(temp_path.unlink, missing_ok=True)
            raise KnowledgeBaseError(
                f"知识库文档数量已达上限（最多 {settings.kb_max_documents_per_user} 篇），请先删除部分文档"
            )

        await asyncio.to_thread(os.replace, temp_path, target_path)
        expires_at = datetime.now(timezone.utc) + timedelta(
            days=settings.kb_retention_days
        )
        try:
            await repository.create_document(
                session,
                doc_id=doc_id,
                user_id=user_id,
                file_name=safe_name,
                file_type=file_type,
                file_size=total_size,
                file_path=f"{user_id}/{doc_id}.{file_type}",
                expires_at=expires_at,
            )
        except Exception:
            await asyncio.to_thread(target_path.unlink, missing_ok=True)
            raise
    except KnowledgeBaseError:
        raise
    except Exception as exc:
        logger.error("知识库文档落库失败：doc_id=%s error=%s", doc_id, str(exc)[:300])
        await asyncio.to_thread(temp_path.unlink, missing_ok=True)
        await asyncio.to_thread(target_path.unlink, missing_ok=True)
        raise KnowledgeBaseError("文档上传失败，请稍后重试") from exc

    task = asyncio.create_task(
        _process_document(
            doc_id=doc_id,
            user_id=user_id,
            file_path=str(target_path),
            file_type=file_type,
            file_name=safe_name,
        )
    )
    _kb_background_tasks.add(task)
    task.add_done_callback(_kb_background_tasks.discard)

    logger.info(
        "知识库文档已上传，开始后台解析：doc_id=%s user_id=%s file_name=%s size=%s",
        doc_id,
        user_id,
        safe_name,
        total_size,
    )
    return KnowledgeUploadResponse(
        doc_id=doc_id, file_name=safe_name, status="processing"
    )


async def _process_document(
    *,
    doc_id: str,
    user_id: int,
    file_path: str,
    file_type: str,
    file_name: str,
) -> None:
    """后台解析文档：加载分块（线程池）→ 向量化入库 → 更新状态。"""
    try:
        logger.info(
            "知识库文档解析开始：doc_id=%s user_id=%s file_type=%s",
            doc_id,
            user_id,
            file_type,
        )
        chunks = await asyncio.to_thread(
            parse_and_split_document,
            file_path,
            file_type=file_type,
            file_name=file_name,
            user_id=user_id,
            doc_id=doc_id,
        )
        if not chunks:
            raise ValueError(EMPTY_CONTENT_ERROR_MESSAGE)

        chunk_count = await vector_store.add_document_chunks(
            user_id=user_id,
            doc_id=doc_id,
            chunks=chunks,
        )

        async with AsyncSessionLocal() as session:
            await repository.update_document_status(
                session,
                doc_id,
                status="ready",
                chunk_count=chunk_count,
            )
        logger.info(
            "知识库文档解析完成：doc_id=%s user_id=%s chunk_count=%s",
            doc_id,
            user_id,
            chunk_count,
        )
    except Exception as exc:
        if isinstance(exc, ValueError):
            error_message = str(exc).strip() or EMPTY_CONTENT_ERROR_MESSAGE
        else:
            error_message = _GENERIC_PROCESSING_ERROR_MESSAGE
        logger.error(
            "知识库文档解析失败：doc_id=%s user_id=%s error_type=%s error=%s",
            doc_id,
            user_id,
            type(exc).__name__,
            str(exc)[:300],
        )
        try:
            await vector_store.delete_document_vectors(user_id, doc_id)
        except Exception as cleanup_exc:
            logger.warning(
                "知识库文档解析失败后清理向量异常：doc_id=%s error=%s",
                doc_id,
                str(cleanup_exc)[:200],
            )
        try:
            async with AsyncSessionLocal() as session:
                await repository.update_document_status(
                    session,
                    doc_id,
                    status="failed",
                    error_message=error_message[:500],
                )
        except Exception as status_exc:
            logger.error(
                "知识库文档失败状态写入异常：doc_id=%s error=%s",
                doc_id,
                str(status_exc)[:200],
            )


async def list_documents(
    session: AsyncSession, *, user_id: int
) -> KnowledgeListResponse:
    rows = await repository.list_documents(session, user_id=user_id)
    items = [KnowledgeDocumentItem.model_validate(row) for row in rows]
    return KnowledgeListResponse(items=items)


async def get_document_status(
    session: AsyncSession, *, user_id: int, doc_id: str
) -> KnowledgeStatusResponse:
    row = await repository.get_document(session, user_id=user_id, doc_id=doc_id)
    if row is None:
        raise KnowledgeBaseError(_DOC_EXPIRED_MESSAGE)
    return KnowledgeStatusResponse(
        doc_id=row.doc_id,
        file_name=row.file_name,
        status=row.status,
        chunk_count=row.chunk_count,
        error_message=row.error_message,
    )


async def get_ready_document(
    session: AsyncSession, *, user_id: int, doc_id: str
) -> KbDocument:
    """出题前置校验：文档存在、归属当前用户、未过期且解析完成。"""
    row = await repository.get_document(session, user_id=user_id, doc_id=doc_id)
    if row is None:
        raise KnowledgeBaseError(_DOC_EXPIRED_MESSAGE)
    if row.status == "processing":
        raise KnowledgeBaseError("文档仍在解析中，请稍后重试")
    if row.status == "failed":
        raise KnowledgeBaseError("文档解析失败，无法用于出题，请重新上传")
    if row.status != "ready":
        raise KnowledgeBaseError("文档状态异常，请重新上传")
    return row


async def _delete_document_assets(session: AsyncSession, doc: KbDocument) -> None:
    """按「删向量 → 删本地文件 → 删 kb_documents 行」清理文档资源（幂等）。"""
    try:
        await vector_store.delete_document_vectors(doc.user_id, doc.doc_id)
    except Exception as exc:
        logger.warning(
            "知识库文档向量删除失败：doc_id=%s error=%s",
            doc.doc_id,
            str(exc)[:200],
        )
    await _remove_file_quietly(doc)
    try:
        await repository.delete_document_row(session, doc_id=doc.doc_id)
    except Exception as exc:
        logger.warning(
            "知识库文档数据库记录删除失败：doc_id=%s error=%s",
            doc.doc_id,
            str(exc)[:200],
        )


async def delete_document(
    session: AsyncSession, *, user_id: int, doc_id: str
) -> None:
    row = await repository.get_document(session, user_id=user_id, doc_id=doc_id)
    if row is None:
        raise KnowledgeBaseError(_DOC_NOT_FOUND_MESSAGE)
    await _delete_document_assets(session, row)


async def recover_stale_kb_documents() -> int:
    """启动时回收上一个进程遗留的 processing 文档为 failed。"""
    try:
        async with AsyncSessionLocal() as session:
            count = await repository.fail_stale_processing_documents(
                session, error_message=_STALE_PROCESSING_ERROR_MESSAGE
            )
    except Exception as exc:
        logger.error("启动回收遗留知识库处理中文档失败：%s", str(exc)[:300])
        return 0
    if count:
        logger.warning("启动已回收遗留知识库处理中文档：count=%s", count)
    return count


async def cleanup_expired_documents() -> int:
    """清理全部已过期文档（删向量 → 删文件 → 删记录），返回清理数量。"""
    cleaned = 0
    try:
        async with AsyncSessionLocal() as session:
            expired_docs = await repository.list_expired_documents(session)
            for doc in expired_docs:
                try:
                    await vector_store.delete_document_vectors(
                        doc.user_id, doc.doc_id
                    )
                except Exception as exc:
                    logger.warning(
                        "过期文档向量清理失败，跳过本次记录删除以便重试：doc_id=%s error=%s",
                        doc.doc_id,
                        str(exc)[:200],
                    )
                    continue
                await _remove_file_quietly(doc)
                try:
                    await repository.delete_document_row(
                        session, doc_id=doc.doc_id, user_id=doc.user_id
                    )
                    cleaned += 1
                except Exception as exc:
                    logger.warning(
                        "过期文档记录删除失败：doc_id=%s error=%s",
                        doc.doc_id,
                        str(exc)[:200],
                    )
    except Exception as exc:
        logger.error("过期知识库文档清理任务异常：%s", str(exc)[:300])
    if cleaned:
        logger.info("过期知识库文档清理完成：count=%s", cleaned)
    return cleaned


async def kb_cleanup_loop() -> None:
    """周期清理过期文档的后台协程（由 FastAPI lifespan 启动与取消）。"""
    settings = get_settings()
    while True:
        await asyncio.sleep(settings.kb_cleanup_interval_seconds)
        try:
            await cleanup_expired_documents()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # pragma: no cover - 兜底日志
            logger.error("周期知识库清理协程异常：%s", str(exc)[:300])

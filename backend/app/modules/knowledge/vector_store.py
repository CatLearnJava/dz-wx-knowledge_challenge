"""PGVector 向量存储与直接 SQL 辅助（按 user_id + doc_id 强制隔离）。

- 向量写入/召回使用 LangChain 官方 ``langchain-postgres`` 的 ``PGVector``；
- 按文档删除向量、关键词（pg_trgm）召回、读取文档标题路径使用 psycopg 直接 SQL；
- 集合固定为 ``kb_documents``，全部查询强制带 ``user_id`` + ``doc_id`` 过滤。

兼容性说明（Python 3.14.5 / Windows 实测）：
psycopg3 的异步连接不支持 Windows 默认的 ProactorEventLoop；因此 PGVector 采用同步模式，
psycopg 直接 SQL 也采用同步连接，统一通过 ``asyncio.to_thread`` 放到线程池执行，
既不阻塞事件循环，也不依赖特定事件循环实现。
"""

from __future__ import annotations

import asyncio
import json
import threading
from typing import Any

import psycopg
from langchain_core.documents import Document
from langchain_postgres.vectorstores import PGVector

from app.core.config import get_settings
from app.core.logging import get_logger
from app.modules.knowledge.embeddings import get_embeddings
from app.modules.knowledge.parser import DocumentChunk

logger = get_logger(__name__)

KB_COLLECTION_NAME = "kb_documents"

_vector_store: PGVector | None = None
_vector_store_url: str | None = None
_vector_store_lock = threading.Lock()


def _get_database_urls() -> tuple[str, str]:
    """返回 (SQLAlchemy+psycopg URL, 纯 psycopg DSN)。"""
    raw = get_settings().database_url.strip()
    sqlalchemy_url = raw
    for prefix in ("postgresql+asyncpg://", "postgresql://"):
        if sqlalchemy_url.startswith(prefix):
            sqlalchemy_url = "postgresql+psycopg://" + sqlalchemy_url[len(prefix) :]
            break
    if not sqlalchemy_url.startswith("postgresql+psycopg://"):
        raise ValueError("DATABASE_URL 必须是 PostgreSQL 连接串")
    dsn = sqlalchemy_url.replace("postgresql+psycopg://", "postgresql://", 1)
    return sqlalchemy_url, dsn


def get_vector_store() -> PGVector:
    """获取模块级复用的 PGVector 实例（同步模式，调用方放线程池）。"""
    global _vector_store, _vector_store_url
    settings = get_settings()
    sqlalchemy_url, _ = _get_database_urls()
    with _vector_store_lock:
        if _vector_store is None or _vector_store_url != sqlalchemy_url:
            _vector_store = PGVector(
                embeddings=get_embeddings(),
                connection=sqlalchemy_url,
                collection_name=KB_COLLECTION_NAME,
                embedding_length=settings.kb_embedding_dimension,
                use_jsonb=True,
                create_extension=False,
            )
            _vector_store_url = sqlalchemy_url
        return _vector_store


def _close_vector_store_sync() -> None:
    global _vector_store, _vector_store_url
    with _vector_store_lock:
        store = _vector_store
        _vector_store = None
        _vector_store_url = None
    engine = getattr(store, "_engine", None) if store is not None else None
    if engine is not None:
        engine.dispose()


async def close_vector_store() -> None:
    """关闭 PGVector 内部引擎并清理引用（应用退出时调用）。"""
    await asyncio.to_thread(_close_vector_store_sync)


def _open_sync_connection() -> psycopg.Connection:
    _, dsn = _get_database_urls()
    return psycopg.connect(dsn)


def _delete_document_vectors_sync(user_id: int, doc_id: str) -> int:
    with _open_sync_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                DELETE FROM langchain_pg_embedding
                WHERE collection_id = (
                        SELECT uuid FROM langchain_pg_collection
                        WHERE name = %s
                        LIMIT 1
                      )
                  AND cmetadata->>'user_id' = %s
                  AND cmetadata->>'doc_id' = %s
                """,
                (KB_COLLECTION_NAME, str(user_id), doc_id),
            )
            deleted = int(cur.rowcount or 0)
        conn.commit()
    return deleted


async def delete_document_vectors(user_id: int, doc_id: str) -> int:
    """按 user_id + doc_id 删除文档全部向量，返回删除数量。"""
    deleted = await asyncio.to_thread(
        _delete_document_vectors_sync, user_id, doc_id
    )
    logger.info(
        "知识库向量删除完成：user_id=%s doc_id=%s deleted=%s",
        user_id,
        doc_id,
        deleted,
    )
    return deleted


def _add_embeddings_sync(
    texts: list[str],
    vectors: list[list[float]],
    metadatas: list[dict[str, Any]],
    ids: list[str],
) -> None:
    store = get_vector_store()
    store.add_embeddings(
        texts=texts,
        embeddings=vectors,
        metadatas=metadatas,
        ids=ids,
    )


async def add_document_chunks(
    user_id: int,
    doc_id: str,
    chunks: list[DocumentChunk],
) -> int:
    """批量向量化并写入 PGVector，返回写入分块数量。

    向量化文本使用带标题前缀的 ``embedding_text``；存入 ``document`` 的是原始正文，
    元数据写入 ``cmetadata``，检索时再按来源标签拼装上下文。
    """
    if not chunks:
        return 0

    settings = get_settings()
    embeddings = get_embeddings()
    embedding_texts = [chunk.embedding_text for chunk in chunks]
    vectors = await embeddings.aembed_documents(embedding_texts)
    if len(vectors) != len(chunks):
        raise RuntimeError("向量化返回数量与分块数量不一致")
    if vectors and len(vectors[0]) != settings.kb_embedding_dimension:
        raise RuntimeError(
            f"向量维度 {len(vectors[0])} 与存储维度 {settings.kb_embedding_dimension} 不一致"
        )

    metadatas = [
        {**chunk.metadata, "user_id": int(user_id), "doc_id": doc_id}
        for chunk in chunks
    ]
    texts = [chunk.content for chunk in chunks]
    ids = [
        f"{doc_id}:{int(chunk.metadata['chunk_index'])}:{chunk.metadata['content_hash']}"
        for chunk in chunks
    ]

    await asyncio.to_thread(_add_embeddings_sync, texts, vectors, metadatas, ids)
    logger.info(
        "知识库向量写入完成：user_id=%s doc_id=%s chunk_count=%s",
        user_id,
        doc_id,
        len(ids),
    )
    return len(ids)


def _search_dense_sync(
    embedding: list[float],
    k: int,
    filter_dict: dict[str, Any],
) -> list[tuple[Document, float]]:
    store = get_vector_store()
    results = store.similarity_search_with_score_by_vector(
        embedding=embedding,
        k=k,
        filter=filter_dict,
    )
    return list(results)


async def search_dense(
    user_id: int,
    doc_id: str,
    query: str,
    *,
    k: int,
) -> list[tuple[Document, float]]:
    """PGVector 向量召回，返回 (Document, cosine_distance) 列表。"""
    embedding = await get_embeddings().aembed_query(query)
    return await asyncio.to_thread(
        _search_dense_sync,
        embedding,
        k,
        {"user_id": int(user_id), "doc_id": doc_id},
    )


def _keyword_search_sync(
    user_id: int,
    doc_id: str,
    query: str,
    k: int,
    min_similarity: float,
) -> list[dict[str, Any]]:
    combined_expr = (
        "coalesce(e.cmetadata->>'heading', '') || ' ' || coalesce(e.document, '')"
    )
    sql = f"""
        SELECT e.id,
               e.document,
               e.cmetadata,
               GREATEST(
                   similarity({combined_expr}, %(query)s),
                   word_similarity(%(query)s, {combined_expr}),
                   word_similarity({combined_expr}, %(query)s)
               ) AS score
        FROM langchain_pg_embedding e
        JOIN langchain_pg_collection c ON c.uuid = e.collection_id
        WHERE c.name = %(collection)s
          AND e.cmetadata->>'user_id' = %(user_id)s
          AND e.cmetadata->>'doc_id' = %(doc_id)s
          AND GREATEST(
                  similarity({combined_expr}, %(query)s),
                  word_similarity(%(query)s, {combined_expr}),
                  word_similarity({combined_expr}, %(query)s)
              ) >= %(min_similarity)s
        ORDER BY score DESC, e.id ASC
        LIMIT %(limit)s
    """
    with _open_sync_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql,
                {
                    "query": query,
                    "collection": KB_COLLECTION_NAME,
                    "user_id": str(user_id),
                    "doc_id": doc_id,
                    "min_similarity": float(min_similarity),
                    "limit": int(k),
                },
            )
            rows = cur.fetchall()

    results: list[dict[str, Any]] = []
    for row in rows:
        cmetadata = row[2]
        if isinstance(cmetadata, str):
            try:
                cmetadata = json.loads(cmetadata)
            except ValueError:
                cmetadata = {}
        results.append(
            {
                "id": str(row[0]),
                "content": str(row[1] or ""),
                "metadata": cmetadata if isinstance(cmetadata, dict) else {},
                "score": float(row[3] or 0.0),
            }
        )
    return results


async def keyword_search(
    user_id: int,
    doc_id: str,
    query: str,
    *,
    k: int,
    min_similarity: float,
) -> list[dict[str, Any]]:
    """基于 pg_trgm 的关键词召回，返回按相似度降序的候选列表。"""
    return await asyncio.to_thread(
        _keyword_search_sync, user_id, doc_id, query, k, min_similarity
    )


def _get_document_headings_sync(
    user_id: int, doc_id: str, limit: int
) -> list[str]:
    with _open_sync_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT DISTINCT e.cmetadata->>'heading' AS heading
                FROM langchain_pg_embedding e
                JOIN langchain_pg_collection c ON c.uuid = e.collection_id
                WHERE c.name = %s
                  AND e.cmetadata->>'user_id' = %s
                  AND e.cmetadata->>'doc_id' = %s
                  AND coalesce(e.cmetadata->>'heading', '') <> ''
                ORDER BY heading
                LIMIT %s
                """,
                (KB_COLLECTION_NAME, str(user_id), doc_id, int(limit)),
            )
            rows = cur.fetchall()
    return [str(row[0]) for row in rows if row[0]]


async def get_document_headings(
    user_id: int, doc_id: str, *, limit: int = 12
) -> list[str]:
    """读取文档内已入库的不同标题路径，用于模板型提问构造检索 query。"""
    return await asyncio.to_thread(
        _get_document_headings_sync, user_id, doc_id, limit
    )


__all__ = [
    "KB_COLLECTION_NAME",
    "add_document_chunks",
    "close_vector_store",
    "delete_document_vectors",
    "get_document_headings",
    "get_vector_store",
    "keyword_search",
    "search_dense",
]

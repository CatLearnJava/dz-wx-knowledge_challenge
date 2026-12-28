"""知识库混合检索：向量召回 + pg_trgm 关键词召回 + RRF 融合 + DashScope Rerank。

流水线：
1. 构造检索 query（模板型提问使用文件名 + 章节标题，具体主题使用用户输入）；
2. 向量召回 fetch_k=20，关键词召回 fetch_k=20，RRF(k=60) 融合取候选 12 条；
3. DashScope gte-rerank-v2 重排取 top 4（超时/异常/未配置 key 自动降级为 RRF top 4）；
4. 按来源标签格式化上下文，并控制注入 Prompt 的总字符数。

检索为空或底层检索失败会直接抛业务错误，不静默降级为无资料出题。
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, replace
from typing import Any, Callable, Sequence

from app.common.exceptions import KnowledgeBaseError, QuizGenerationError
from app.core.config import get_settings
from app.core.logging import get_logger
from app.modules.knowledge import vector_store
from app.modules.knowledge.vector_store import get_document_headings

logger = get_logger(__name__)

_EMPTY_RETRIEVAL_MESSAGE = "未在知识库中检索到与问题相关的内容，请尝试换个主题或重新描述问题"
_RETRIEVAL_FAILED_MESSAGE = "知识库检索失败，请稍后重试"
_RERANK_DEGRADED_MESSAGE = "知识库重排未生效，已使用基础检索结果"

# 模板型提问中需要剔除的泛化词；剔除后剩余有效主题不足 2 字则视为泛化提问
_GENERIC_TOKENS = (
    "请基于我上传的知识库文档",
    "请基于我上传的文档",
    "请基于以上知识库文档",
    "请基于以下知识库文档",
    "请根据我上传的知识库文档",
    "请根据我上传的文档",
    "请根据知识库文档",
    "请基于知识库文档",
    "请基于文档",
    "请根据文档",
    "我上传的知识库文档",
    "我上传的文档",
    "知识库文档",
    "生成一套闯关题",
    "生成一套题",
    "生成闯关题",
    "生成题目",
    "来一套闯关题",
    "一套闯关题",
    "闯关题目",
    "闯关题",
    "知识库",
    "文档",
    "帮我",
    "请",
    "基于",
    "根据",
    "生成",
    "出题",
    "一套",
    "一些",
    "相关",
    "题目",
    "内容",
    "吧",
    "吗",
)
_PUNCTUATION_RE = re.compile(r"[《》〈〉“”‘’\"'（）()【】\[\]，。！？、,.!?;；:：\s_\-—]+")


@dataclass
class RetrievedChunk:
    """检索流水线中的候选分块。"""

    chunk_id: str
    content: str
    metadata: dict[str, Any]
    dense_rank: int | None = None
    keyword_rank: int | None = None
    rrf_score: float = 0.0
    rerank_score: float | None = None

    @property
    def source_label(self) -> str:
        label = str(self.metadata.get("source_label") or "").strip()
        if label:
            return label
        return str(self.metadata.get("file_name") or "知识库文档")


def build_retrieval_query(
    user_input: str,
    file_name: str,
    headings: Sequence[str] = (),
) -> str:
    """根据用户输入构造检索 query。

    - 具体主题：直接使用用户输入（信息量最完整）；
    - 模板/泛化提问（如「请基于我上传的知识库文档《xxx》生成一套闯关题」）：
      直接 embedding 模板句会稀释语义，改用「文件名 + 章节标题」构造 query。
    """
    raw_input = (user_input or "").strip()
    if not raw_input:
        return _join_file_and_headings(file_name, headings)

    residual = raw_input
    file_name = (file_name or "").strip()
    if file_name:
        residual = residual.replace(file_name, "")
        stem = re.sub(r"\.[A-Za-z0-9]+$", "", file_name)
        if stem and stem != file_name:
            residual = residual.replace(stem, "")
    # 模板句里的书名号文档名可能来自旧缓存/临时文件名，统一剔除后再判断是否泛化提问
    residual = re.sub(r"《[^》]*》", "", residual)
    for token in _GENERIC_TOKENS:
        residual = residual.replace(token, "")
    residual = _PUNCTUATION_RE.sub("", residual).strip()

    if len(residual) >= 2:
        return raw_input
    return _join_file_and_headings(file_name, headings)


def _join_file_and_headings(file_name: str, headings: Sequence[str]) -> str:
    parts: list[str] = []
    if (file_name or "").strip():
        parts.append(file_name.strip())
    seen: set[str] = set()
    for heading in headings or ():
        text = str(heading or "").strip()
        if text and text not in seen:
            seen.add(text)
            parts.append(text)
        if len(parts) >= 9:
            break
    return " ".join(parts).strip() or "知识库文档内容"


def _chunk_id_from_document(
    document_id: str | None, metadata: dict[str, Any]
) -> str:
    if document_id:
        return str(document_id)
    return (
        f"{metadata.get('doc_id', '')}:{metadata.get('chunk_index', '')}:"
        f"{metadata.get('content_hash', '')}"
    )


def fuse_rrf(
    dense_chunks: Sequence[RetrievedChunk],
    keyword_chunks: Sequence[RetrievedChunk],
    *,
    rrf_k: int = 60,
    candidate_k: int = 12,
) -> list[RetrievedChunk]:
    """RRF 融合：score = Σ 1/(k + rank)，按融合分降序取前 candidate_k 条。"""
    merged: dict[str, RetrievedChunk] = {}
    for rank, item in enumerate(dense_chunks, start=1):
        entry = merged.get(item.chunk_id)
        if entry is None:
            entry = replace(item)
            merged[item.chunk_id] = entry
        entry.dense_rank = rank
        entry.rrf_score += 1.0 / (rrf_k + rank)

    for rank, item in enumerate(keyword_chunks, start=1):
        entry = merged.get(item.chunk_id)
        if entry is None:
            entry = replace(item)
            merged[item.chunk_id] = entry
        entry.keyword_rank = rank
        entry.rrf_score += 1.0 / (rrf_k + rank)

    ordered = sorted(
        merged.values(),
        key=lambda item: (
            -item.rrf_score,
            item.dense_rank if item.dense_rank is not None else 10**6,
            item.keyword_rank if item.keyword_rank is not None else 10**6,
        ),
    )
    return ordered[: max(1, candidate_k)]


def _extract_rerank_results(output: Any) -> list[Any]:
    if isinstance(output, dict):
        return list(output.get("results") or [])
    results = getattr(output, "results", None)
    return list(results or [])


def _call_dashscope_rerank(
    query: str,
    documents: list[str],
    *,
    top_n: int,
    model: str,
    api_key: str,
) -> list[Any]:
    """同步调用 DashScope Rerank（实际执行放在线程池，外层加超时）。"""
    from dashscope import rerank

    response = rerank.TextReRank.call(
        model=model,
        query=query,
        documents=documents,
        top_n=top_n,
        api_key=api_key,
        return_documents=False,
    )
    status_code = getattr(response, "status_code", None)
    if status_code != 200:
        message = getattr(response, "message", "") or getattr(response, "code", "")
        raise RuntimeError(f"rerank 状态异常：status={status_code} {str(message)[:200]}")
    return _extract_rerank_results(getattr(response, "output", None))


async def rerank_candidates(
    query: str,
    candidates: list[RetrievedChunk],
    *,
    top_n: int,
    on_degraded: Callable[[str], None] | None = None,
) -> tuple[list[RetrievedChunk], bool]:
    """对 RRF 候选做 DashScope Rerank；任何异常/超时降级为 RRF 前 top_n 条。

    返回 ``(结果列表, 是否实际使用了 rerank)``。
    """
    if not candidates:
        return [], False

    settings = get_settings()
    fallback = candidates[:top_n]
    if not settings.rerank_enabled:
        logger.info("Rerank 已关闭（RERANK_ENABLED=false），直接使用 RRF 排序结果")
        return fallback, False

    api_key = (settings.dashscope_api_key or "").strip()
    model = (settings.dashscope_rerank_model or "").strip()
    if not api_key or not model:
        logger.warning("未配置 DashScope Rerank Key 或模型名，降级为 RRF 排序结果")
        if on_degraded is not None:
            on_degraded(_RERANK_DEGRADED_MESSAGE)
        return fallback, False

    documents = [
        f"{item.source_label}\n{item.content[:2000]}".strip() for item in candidates
    ]
    try:
        raw_results = await asyncio.wait_for(
            asyncio.to_thread(
                _call_dashscope_rerank,
                query,
                documents,
                top_n=min(top_n, len(candidates)),
                model=model,
                api_key=api_key,
            ),
            timeout=settings.rerank_timeout_seconds,
        )
    except asyncio.TimeoutError:
        logger.warning(
            "DashScope Rerank 超时降级：timeout=%ss candidates=%s",
            settings.rerank_timeout_seconds,
            len(candidates),
        )
        if on_degraded is not None:
            on_degraded(_RERANK_DEGRADED_MESSAGE)
        return fallback, False
    except Exception as exc:
        logger.warning(
            "DashScope Rerank 失败降级：error_type=%s error=%s",
            type(exc).__name__,
            str(exc)[:300],
        )
        if on_degraded is not None:
            on_degraded(_RERANK_DEGRADED_MESSAGE)
        return fallback, False

    ranked: list[tuple[float, RetrievedChunk]] = []
    used_indexes: set[int] = set()
    for item in raw_results:
        if isinstance(item, dict):
            index = item.get("index")
            score = item.get("relevance_score")
        else:
            index = getattr(item, "index", None)
            score = getattr(item, "relevance_score", None)
        try:
            idx = int(index)
            score_value = float(score)
        except (TypeError, ValueError):
            continue
        if idx < 0 or idx >= len(candidates) or idx in used_indexes:
            continue
        used_indexes.add(idx)
        ranked.append((score_value, replace(candidates[idx], rerank_score=score_value)))

    if not ranked:
        logger.warning("DashScope Rerank 返回为空或格式异常，降级为 RRF 排序结果")
        if on_degraded is not None:
            on_degraded(_RERANK_DEGRADED_MESSAGE)
        return fallback, False

    ranked.sort(key=lambda pair: -pair[0])
    return [chunk for _, chunk in ranked[:top_n]], True


def format_rag_context(
    chunks: Sequence[RetrievedChunk],
    *,
    max_chars: int,
) -> str:
    """按来源标签格式化检索上下文，总长度不超过 max_chars。"""
    if not chunks or max_chars <= 0:
        return ""

    blocks: list[str] = []
    used = 0
    for index, chunk in enumerate(chunks, start=1):
        header = f"【资料{index}｜来源：{chunk.source_label}】"
        body = chunk.content.strip()
        if not body:
            continue
        remaining = max_chars - used
        if remaining <= len(header) + 20:
            break
        allowed_body = max(remaining - len(header) - 2, 0)
        if len(body) > allowed_body:
            body = body[:allowed_body]
        block = f"{header}\n{body}"
        if blocks:
            used += 2  # 块间空行
        blocks.append(block)
        used += len(block)
        if used >= max_chars:
            break
    return "\n\n".join(blocks)[:max_chars].strip()


def _normalize_metadata(metadata: Any) -> dict[str, Any]:
    return metadata if isinstance(metadata, dict) else {}


async def fetch_rag_context(
    *,
    user_id: int,
    doc_id: str,
    file_name: str,
    user_input: str,
    on_degraded: Callable[[str], None] | None = None,
) -> str:
    """执行完整混合检索流水线并返回带来源标签的上下文。

    何时调用：出题请求 doc_id 非空且文档已校验为 ready 时。
    检索结果为空抛 ``KnowledgeBaseError``；底层检索失败抛 ``QuizGenerationError``。
    """
    settings = get_settings()

    try:
        headings = await get_document_headings(user_id, doc_id)
    except Exception as exc:
        logger.warning(
            "读取知识库文档标题失败，仅使用文件名构造 query：doc_id=%s error=%s",
            doc_id,
            str(exc)[:200],
        )
        headings = []

    query = build_retrieval_query(user_input, file_name, headings)
    logger.info(
        "知识库检索开始：user_id=%s doc_id=%s query=%s",
        user_id,
        doc_id,
        query[:100],
    )

    try:
        dense_raw, keyword_raw = await asyncio.gather(
            vector_store.search_dense(
                user_id,
                doc_id,
                query,
                k=settings.kb_dense_fetch_k,
            ),
            vector_store.keyword_search(
                user_id,
                doc_id,
                query,
                k=settings.kb_keyword_fetch_k,
                min_similarity=settings.kb_keyword_min_similarity,
            ),
        )
    except Exception as exc:
        logger.error(
            "知识库混合检索失败：user_id=%s doc_id=%s error_type=%s error=%s",
            user_id,
            doc_id,
            type(exc).__name__,
            str(exc)[:300],
        )
        raise QuizGenerationError(_RETRIEVAL_FAILED_MESSAGE) from exc

    dense_chunks: list[RetrievedChunk] = []
    for document, _distance in dense_raw:
        metadata = _normalize_metadata(getattr(document, "metadata", None))
        dense_chunks.append(
            RetrievedChunk(
                chunk_id=_chunk_id_from_document(
                    getattr(document, "id", None), metadata
                ),
                content=str(getattr(document, "page_content", "") or ""),
                metadata=metadata,
            )
        )

    keyword_chunks = [
        RetrievedChunk(
            chunk_id=str(item.get("id") or ""),
            content=str(item.get("content") or ""),
            metadata=_normalize_metadata(item.get("metadata")),
        )
        for item in keyword_raw
    ]

    candidates = fuse_rrf(
        dense_chunks,
        keyword_chunks,
        rrf_k=settings.kb_rrf_k,
        candidate_k=settings.kb_fusion_candidate_k,
    )
    if not candidates:
        logger.warning(
            "知识库检索为空：user_id=%s doc_id=%s dense=%s keyword=%s",
            user_id,
            doc_id,
            len(dense_chunks),
            len(keyword_chunks),
        )
        raise KnowledgeBaseError(_EMPTY_RETRIEVAL_MESSAGE)

    top_n = min(settings.kb_retrieve_top_k, settings.rerank_top_n)
    selected, rerank_used = await rerank_candidates(
        query,
        candidates,
        top_n=top_n,
        on_degraded=on_degraded,
    )
    context = format_rag_context(
        selected, max_chars=settings.rag_context_max_chars
    )
    if not context:
        raise KnowledgeBaseError(_EMPTY_RETRIEVAL_MESSAGE)

    logger.info(
        "知识库检索完成：user_id=%s doc_id=%s dense=%s keyword=%s fused=%s "
        "rerank_used=%s selected=%s context_chars=%s",
        user_id,
        doc_id,
        len(dense_chunks),
        len(keyword_chunks),
        len(candidates),
        rerank_used,
        len(selected),
        len(context),
    )
    return context


__all__ = [
    "RetrievedChunk",
    "build_retrieval_query",
    "fetch_rag_context",
    "format_rag_context",
    "fuse_rrf",
    "rerank_candidates",
]

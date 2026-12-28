"""知识库解析分块与混合检索纯函数单测（不访问外部服务/数据库）。"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from app.common.exceptions import KnowledgeBaseError, QuizGenerationError
from app.modules.knowledge import retrieval
from app.modules.knowledge.parser import (
    EMPTY_CONTENT_ERROR_MESSAGE,
    DocumentChunk,
    get_extension,
    parse_and_split_document,
)
from app.modules.knowledge.retrieval import (
    RetrievedChunk,
    build_retrieval_query,
    fetch_rag_context,
    format_rag_context,
    fuse_rrf,
    rerank_candidates,
)


def _chunk(chunk_id: str, content: str, *, label: str = "笔记.md") -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=chunk_id,
        content=content,
        metadata={
            "doc_id": "doc_test",
            "file_name": "笔记.md",
            "chunk_index": 0,
            "content_hash": chunk_id,
            "source_label": label,
        },
    )


def test_get_extension_case_insensitive():
    assert get_extension("A.PDF") == "pdf"
    assert get_extension("notes.tar.MD") == "md"
    assert get_extension("noext") == ""


def test_parse_markdown_preserves_heading_path_and_metadata(tmp_path):
    md = """
# 第一章 Python 基础

Python 列表推导式可以快速生成列表。

## 1.1 函数

函数使用 def 定义，返回值使用 return。
"""
    path = tmp_path / "python.md"
    path.write_text(md, encoding="utf-8")

    chunks = parse_and_split_document(
        str(path),
        file_type="md",
        file_name="python.md",
        user_id=7,
        doc_id="doc_md",
    )

    assert chunks
    headings = [chunk.metadata["heading"] for chunk in chunks]
    assert any(item and "第一章 Python 基础" in item for item in headings)
    assert any(
        item and "第一章 Python 基础 > 1.1 函数" in item for item in headings
    )
    first = chunks[0]
    for key in (
        "user_id",
        "doc_id",
        "file_name",
        "chunk_index",
        "page",
        "heading",
        "source_label",
        "char_count",
        "content_hash",
    ):
        assert key in first.metadata
    assert first.metadata["user_id"] == 7
    assert first.metadata["doc_id"] == "doc_md"
    assert first.metadata["source_label"].startswith("python.md · ")
    assert first.metadata["char_count"] == len(first.content)
    assert first.metadata["content_hash"]
    assert first.metadata["chunk_index"] == 0
    assert [c.metadata["chunk_index"] for c in chunks] == list(range(len(chunks)))
    # 向量化文本带标题前缀
    assert "第一章 Python 基础" in chunks[0].embedding_text
    assert chunks[0].content in chunks[0].embedding_text


def test_parse_txt_and_empty_file(tmp_path):
    txt_path = tmp_path / "empty.txt"
    txt_path.write_text("   \n\n", encoding="utf-8")
    with pytest.raises(ValueError, match=EMPTY_CONTENT_ERROR_MESSAGE):
        parse_and_split_document(
            str(txt_path),
            file_type="txt",
            file_name="empty.txt",
            user_id=1,
            doc_id="doc_empty",
        )

    normal = tmp_path / "normal.txt"
    normal.write_text("第一段内容。\n\n" + "第二段内容。" * 200, encoding="utf-8")
    chunks = parse_and_split_document(
        str(normal),
        file_type="txt",
        file_name="normal.txt",
        user_id=1,
        doc_id="doc_txt",
    )
    assert len(chunks) >= 2
    assert all(chunk.metadata["page"] is None for chunk in chunks)
    assert all(chunk.metadata["source_label"] == "normal.txt" for chunk in chunks)


def test_parse_pdf_preserves_page_number(tmp_path):
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    for text in ("Page one content about Python.", "Page two content about lists."):
        page = writer.add_blank_page(width=200, height=200)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        font_ref = writer._add_object(font)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
        )
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 10 100 Td ({text}) Tj ET".encode("latin-1"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    pdf_path = tmp_path / "sample.pdf"
    with open(pdf_path, "wb") as f:
        writer.write(f)

    chunks = parse_and_split_document(
        str(pdf_path),
        file_type="pdf",
        file_name="sample.pdf",
        user_id=2,
        doc_id="doc_pdf",
    )
    pages = {chunk.metadata["page"] for chunk in chunks}
    assert pages == {1, 2}
    assert any("第1页" in chunk.metadata["source_label"] for chunk in chunks)


def test_build_retrieval_query_template_vs_specific():
    headings = ["第一章 Python 基础", "1.1 函数", "1.2 列表推导式"]
    template = "请基于我上传的知识库文档《python笔记.md》生成一套闯关题"
    generic_query = build_retrieval_query(template, "python笔记.md", headings)
    assert "python笔记.md" in generic_query
    assert "列表推导式" in generic_query

    # 旧缓存里的临时文件名与真实文档名不一致时，仍应按泛化模板处理
    stale_template = (
        "请基于我上传的知识库文档《QrwDCtu0XMJzf6ea650389e2d5985d55cf249ee69d18.md》"
        "生成一套闯关题"
    )
    stale_query = build_retrieval_query(stale_template, "python笔记.md", headings)
    assert stale_query.startswith("python笔记.md")
    assert "列表推导式" in stale_query
    assert "QrwDCtu" not in stale_query

    specific = build_retrieval_query("列表推导式和函数的区别", "python笔记.md", headings)
    assert specific == "列表推导式和函数的区别"

    # 空输入同样使用文件名 + 标题
    assert "第一章 Python 基础" in build_retrieval_query("", "python笔记.md", headings)


def test_fuse_rrf_merges_ranks_and_truncates():
    dense = [_chunk("a", "A"), _chunk("b", "B"), _chunk("c", "C")]
    keyword = [_chunk("c", "C"), _chunk("a", "A")]
    fused = fuse_rrf(dense, keyword, rrf_k=60, candidate_k=2)

    assert len(fused) == 2
    # a: dense rank1 + keyword rank2；c: dense rank3 + keyword rank1
    assert fused[0].chunk_id == "a"
    assert fused[0].dense_rank == 1
    assert fused[0].keyword_rank == 2
    assert fused[0].rrf_score == pytest.approx(1 / 61 + 1 / 62)
    assert fused[1].chunk_id == "c"
    assert fused[1].rrf_score == pytest.approx(1 / 63 + 1 / 61)


def test_format_rag_context_labels_and_truncates():
    chunks = [
        _chunk("a", "第一段内容" * 20, label="笔记.md · 第一章"),
        _chunk("b", "第二段内容" * 20, label="笔记.md · 第二章"),
    ]
    context = format_rag_context(chunks, max_chars=120)
    assert "【资料1｜来源：笔记.md · 第一章】" in context
    assert len(context) <= 120

    empty = format_rag_context([], max_chars=100)
    assert empty == ""


async def test_rerank_success_and_fallback(monkeypatch):
    candidates = [_chunk("a", "A"), _chunk("b", "B"), _chunk("c", "C")]
    settings = retrieval.get_settings()
    monkeypatch.setattr(settings, "rerank_enabled", True)
    monkeypatch.setattr(settings, "dashscope_api_key", "test-key")
    monkeypatch.setattr(settings, "dashscope_rerank_model", "gte-rerank-v2")

    def fake_rerank(query, documents, *, top_n, model, api_key):
        assert top_n == 2
        return [
            {"index": 2, "relevance_score": 0.9},
            {"index": 0, "relevance_score": 0.5},
        ]

    monkeypatch.setattr(retrieval, "_call_dashscope_rerank", fake_rerank)
    selected, used = await rerank_candidates("q", candidates, top_n=2)
    assert used is True
    assert [item.chunk_id for item in selected] == ["c", "a"]
    assert selected[0].rerank_score == pytest.approx(0.9)

    def fail_rerank(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(retrieval, "_call_dashscope_rerank", fail_rerank)
    degraded_messages: list[str] = []
    selected, used = await rerank_candidates(
        "q", candidates, top_n=2, on_degraded=degraded_messages.append
    )
    assert used is False
    assert [item.chunk_id for item in selected] == ["a", "b"]
    assert degraded_messages == ["知识库重排未生效，已使用基础检索结果"]


async def test_rerank_disabled_or_no_key_falls_back(monkeypatch):
    candidates = [_chunk("a", "A"), _chunk("b", "B")]
    settings = retrieval.get_settings()

    monkeypatch.setattr(settings, "rerank_enabled", False)
    selected, used = await rerank_candidates("q", candidates, top_n=1)
    assert used is False
    assert [item.chunk_id for item in selected] == ["a"]

    monkeypatch.setattr(settings, "rerank_enabled", True)
    monkeypatch.setattr(settings, "dashscope_api_key", "")
    messages: list[str] = []
    selected, used = await rerank_candidates(
        "q", candidates, top_n=1, on_degraded=messages.append
    )
    assert used is False
    assert messages


async def test_fetch_rag_context_empty_list_or_failure_raises(monkeypatch):
    settings = retrieval.get_settings()
    monkeypatch.setattr(settings, "dashscope_api_key", "")

    async def empty_dense(*args, **kwargs):
        return []

    async def empty_keyword(*args, **kwargs):
        return []

    async def fake_headings(*args, **kwargs):
        return []

    monkeypatch.setattr(retrieval.vector_store, "search_dense", empty_dense)
    monkeypatch.setattr(retrieval.vector_store, "keyword_search", empty_keyword)
    monkeypatch.setattr(retrieval, "get_document_headings", fake_headings)

    with pytest.raises(KnowledgeBaseError, match="未在知识库中检索到"):
        await fetch_rag_context(
            user_id=1, doc_id="doc_1", file_name="a.md", user_input="主题"
        )

    async def boom(*args, **kwargs):
        raise RuntimeError("db down")

    monkeypatch.setattr(retrieval.vector_store, "search_dense", boom)
    with pytest.raises(QuizGenerationError, match="知识库检索失败"):
        await fetch_rag_context(
            user_id=1, doc_id="doc_1", file_name="a.md", user_input="主题"
        )


async def test_fetch_rag_context_success_end_to_end_with_mocks(monkeypatch):
    settings = retrieval.get_settings()
    monkeypatch.setattr(settings, "dashscope_api_key", "")
    monkeypatch.setattr(settings, "rerank_enabled", True)

    async def fake_headings(*args, **kwargs):
        return ["第一章 Python 基础"]

    async def fake_dense(*args, **kwargs):
        from langchain_core.documents import Document

        doc = Document(
            id="doc_1:0:hash",
            page_content="列表推导式用于快速生成列表。",
            metadata={
                "user_id": 1,
                "doc_id": "doc_1",
                "chunk_index": 0,
                "content_hash": "hash",
                "source_label": "python.md · 第一章 Python 基础",
            },
        )
        return [(doc, 0.2)]

    async def fake_keyword(*args, **kwargs):
        return [
            {
                "id": "doc_1:0:hash",
                "content": "列表推导式用于快速生成列表。",
                "metadata": {
                    "user_id": 1,
                    "doc_id": "doc_1",
                    "chunk_index": 0,
                    "content_hash": "hash",
                    "source_label": "python.md · 第一章 Python 基础",
                },
                "score": 0.9,
            }
        ]

    monkeypatch.setattr(retrieval, "get_document_headings", fake_headings)
    monkeypatch.setattr(retrieval.vector_store, "search_dense", fake_dense)
    monkeypatch.setattr(retrieval.vector_store, "keyword_search", fake_keyword)

    context = await fetch_rag_context(
        user_id=1,
        doc_id="doc_1",
        file_name="python.md",
        user_input="请基于我上传的知识库文档《python.md》生成一套闯关题",
    )
    assert "【资料1｜来源：python.md · 第一章 Python 基础】" in context
    assert "列表推导式用于快速生成列表。" in context

"""知识库文档解析与分块。

不引入 MCP，全部使用本地 Python 库：
- PDF：pypdf，保留页码（1 起始）；
- DOCX：docx2txt；
- Markdown：按标题层级切分并保留标题路径；
- TXT：纯文本读取（UTF-8 优先，失败回退 GB18030）。

所有分块都带来源 meta（写入 PGVector cmetadata）：
user_id / doc_id / file_name / chunk_index / page / heading /
source_label / char_count / content_hash。
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

SUPPORTED_EXTENSIONS = {"pdf", "docx", "md", "txt"}
EMPTY_CONTENT_ERROR_MESSAGE = "文档解析后未提取到任何内容"
PARSE_FAILED_ERROR_MESSAGE = "文档解析失败，请检查文件是否损坏后重试"

_MARKDOWN_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_CHUNK_SEPARATORS = ["\n\n", "\n", "。", "！", "？", "；", "，", " ", ""]


@dataclass
class DocumentChunk:
    """单个分块及其可追溯元数据。"""

    content: str
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def embedding_text(self) -> str:
        """向量化文本：拼接文件名与标题路径，提升标题相关查询的召回率。"""
        file_name = str(self.metadata.get("file_name") or "")
        heading = str(self.metadata.get("heading") or "")
        prefix = "\n".join(part for part in (file_name, heading) if part)
        return f"{prefix}\n{self.content}".strip() if prefix else self.content


def get_extension(filename: str) -> str:
    """提取扩展名（小写、不含点）；无扩展名返回空串。"""
    return Path(filename or "").suffix.lower().lstrip(".")


def _normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    # 压缩过多连续空行，保留段落边界
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _read_plain_text(file_path: str) -> str:
    raw = Path(file_path).read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="ignore")


def _make_source_label(
    file_name: str, heading: str | None, page: int | None
) -> str:
    parts = [file_name]
    if heading:
        parts.append(heading)
    if page is not None:
        parts.append(f"第{page}页")
    return " · ".join(parts)


def _load_blocks(
    file_path: str, file_type: str
) -> list[dict[str, Any]]:
    """按文件类型读取为带 page/heading 的文本块列表。"""
    blocks: list[dict[str, Any]] = []

    if file_type == "pdf":
        from pypdf import PdfReader

        reader = PdfReader(file_path)
        for page_index, page in enumerate(reader.pages, start=1):
            text = _normalize_text(page.extract_text() or "")
            if text:
                blocks.append({"text": text, "page": page_index, "heading": None})
        return blocks

    if file_type == "docx":
        import docx2txt

        text = _normalize_text(docx2txt.process(file_path) or "")
        if text:
            blocks.append({"text": text, "page": None, "heading": None})
        return blocks

    if file_type == "txt":
        text = _normalize_text(_read_plain_text(file_path))
        if text:
            blocks.append({"text": text, "page": None, "heading": None})
        return blocks

    if file_type == "md":
        text = _normalize_text(_read_plain_text(file_path))
        heading_stack: list[tuple[int, str]] = []
        section_lines: list[str] = []
        in_code_fence = False
        has_any_heading = False

        def flush_section() -> None:
            nonlocal section_lines
            content = "\n".join(section_lines).strip()
            section_lines = []
            if not content:
                return
            path = [title for _, title in heading_stack]
            blocks.append(
                {
                    "text": content,
                    "page": None,
                    "heading": " > ".join(path) if path else None,
                }
            )

        for line in text.split("\n"):
            if _FENCE_RE.match(line):
                in_code_fence = not in_code_fence
                section_lines.append(line)
                continue
            match = None if in_code_fence else _MARKDOWN_HEADING_RE.match(line)
            if match is None:
                section_lines.append(line)
                continue
            has_any_heading = True
            flush_section()
            level = len(match.group(1))
            title = match.group(2).strip()
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            if title:
                heading_stack.append((level, title))
        flush_section()

        if not has_any_heading and not blocks:
            # 没有标题的 Markdown 也应按纯文本兜底
            plain = _normalize_text(text)
            if plain:
                blocks.append({"text": plain, "page": None, "heading": None})
        return blocks

    raise ValueError(f"不支持的文件格式：{file_type or '未知'}")


def parse_and_split_document(
    file_path: str,
    *,
    file_type: str,
    file_name: str,
    user_id: int,
    doc_id: str,
) -> list[DocumentChunk]:
    """解析文档并切分为带完整来源元数据的分块列表（同步函数，调用方放线程池）。"""
    normalized_type = (file_type or "").lower().lstrip(".")
    settings = get_settings()
    chunk_size = max(int(settings.kb_chunk_size), 50)
    chunk_overlap = min(int(settings.kb_chunk_overlap), max(chunk_size - 1, 0))

    try:
        blocks = _load_blocks(file_path, normalized_type)
    except ValueError:
        raise
    except Exception as exc:
        logger.warning(
            "文档解析失败：file_type=%s file_name=%s error_type=%s error=%s",
            normalized_type,
            file_name,
            type(exc).__name__,
            str(exc)[:300],
        )
        raise ValueError(PARSE_FAILED_ERROR_MESSAGE) from exc

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=_CHUNK_SEPARATORS,
        keep_separator=True,
        strip_whitespace=True,
    )

    chunks: list[DocumentChunk] = []
    for block in blocks:
        page = block.get("page")
        heading = block.get("heading")
        splits = splitter.split_text(block["text"])
        for split_text in splits:
            content = split_text.strip()
            if not content:
                continue
            chunk_index = len(chunks)
            content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]
            metadata: dict[str, Any] = {
                "user_id": int(user_id),
                "doc_id": doc_id,
                "file_name": file_name,
                "file_type": normalized_type,
                "chunk_index": chunk_index,
                "page": page,
                "heading": heading,
                "source_label": _make_source_label(file_name, heading, page),
                "char_count": len(content),
                "content_hash": content_hash,
            }
            chunks.append(DocumentChunk(content=content, metadata=metadata))

    if not chunks:
        raise ValueError(EMPTY_CONTENT_ERROR_MESSAGE)

    logger.info(
        "文档解析分块完成：doc_id=%s type=%s blocks=%s chunks=%s",
        doc_id,
        normalized_type,
        len(blocks),
        len(chunks),
    )
    return chunks

"""知识库接口契约模型（对齐原项目 HTTP 契约）。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

KnowledgeStatus = Literal["processing", "ready", "failed"]


class KnowledgeUploadResponse(BaseModel):
    """上传文档后的响应。"""

    doc_id: str
    file_name: str
    status: KnowledgeStatus


class KnowledgeDocumentItem(BaseModel):
    """知识库文档列表项。"""

    model_config = ConfigDict(from_attributes=True)

    doc_id: str
    file_name: str
    file_type: str
    file_size: int
    status: KnowledgeStatus
    chunk_count: int
    error_message: str | None = None
    created_at: datetime


class KnowledgeListResponse(BaseModel):
    """知识库文档列表响应。"""

    items: list[KnowledgeDocumentItem] = Field(default_factory=list)


class KnowledgeStatusResponse(BaseModel):
    """文档状态查询响应。"""

    doc_id: str
    file_name: str
    status: KnowledgeStatus
    chunk_count: int
    error_message: str | None = None

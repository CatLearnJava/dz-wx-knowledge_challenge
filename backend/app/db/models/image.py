"""image_generation_logs 表 ORM 模型：AI 配图生成流水（每日次数限制）。

与源 MySQL DDL 一致：本表不定义外键，仅建 (user_id, created_at) 复合索引。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Identity, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ImageGenerationLog(Base):
    __tablename__ = "image_generation_logs"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    quiz_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    question_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    image_url: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("idx_image_gen_logs_user_created", "user_id", "created_at"),
    )

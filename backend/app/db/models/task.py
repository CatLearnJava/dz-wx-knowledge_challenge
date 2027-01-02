"""quiz_tasks 表 ORM 模型：异步出题任务。

源 MySQL ENUM 已在 PG DDL 中替换为 VARCHAR + CHECK 约束，模型保持一致。
注意：DDL 中本表 user_id 没有外键约束，模型同样不声明 ForeignKey。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class QuizTask(Base):
    __tablename__ = "quiz_tasks"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    task_id: Mapped[str] = mapped_column(String(64), nullable=False)
    user_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="pending"
    )
    user_input: Mapped[str] = mapped_column(Text, nullable=False)
    question_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="5"
    )
    difficulty: Mapped[str] = mapped_column(
        String(10), nullable=False, server_default="mixed"
    )
    doc_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    use_web_search: Mapped[bool] = mapped_column(
        nullable=False, server_default="false"
    )
    generate_images: Mapped[bool] = mapped_column(
        nullable=False, server_default="false"
    )
    result_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("task_id", name="uk_quiz_tasks_task_id"),
        UniqueConstraint(
            "user_id",
            "idempotency_key",
            name="uk_quiz_tasks_user_idempotency_key",
        ),
        CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed')",
            name="ck_quiz_tasks_status",
        ),
        Index("idx_quiz_tasks_user_id", "user_id"),
        Index("idx_quiz_tasks_status", "status"),
    )

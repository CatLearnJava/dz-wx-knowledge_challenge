"""quiz_sessions / answer_records / reports 三张闯关域表的 ORM 模型。

注意 answer_records.quiz_id、reports.quiz_id 引用的是 quiz_sessions.quiz_id
（业务唯一键，而非主键 id），与 init_postgres.sql 的外键定义保持一致。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class QuizSession(Base):
    """一次出题 = 一条闯关会话。"""

    __tablename__ = "quiz_sessions"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    quiz_id: Mapped[str] = mapped_column(String(64), nullable=False)
    user_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="SET NULL", onupdate="CASCADE"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    user_input: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 出题来源：web(联网搜索) / knowledge(知识库) / knowledge_web(知识库+联网)
    source_type: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="web"
    )
    # 知识库出题时记录文档信息，供历史记录展示来源与“再来一组”复用同一文档
    doc_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    doc_file_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    use_web_search: Mapped[bool] = mapped_column(
        nullable=False, server_default="false"
    )
    questions_json: Mapped[list] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("quiz_id", name="uk_quiz_sessions_quiz_id"),
        Index("idx_quiz_sessions_user_id", "user_id"),
        Index("idx_quiz_sessions_created_at", "created_at"),
    )


class AnswerRecord(Base):
    """一次闯关的答题记录（整包 JSON 存储）。"""

    __tablename__ = "answer_records"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    quiz_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("quiz_sessions.quiz_id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="SET NULL", onupdate="CASCADE"),
        nullable=True,
    )
    records_json: Mapped[list] = mapped_column(JSONB, nullable=False)
    total_questions: Mapped[int] = mapped_column(Integer, nullable=False)
    correct_count: Mapped[int] = mapped_column(Integer, nullable=False)
    accuracy: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("quiz_id", name="uk_answer_records_quiz_id"),
        Index("idx_answer_records_user_id", "user_id"),
        Index("idx_answer_records_created_at", "created_at"),
    )


class Report(Base):
    """AI 复盘报告（整包 JSON 存储）。"""

    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    quiz_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("quiz_sessions.quiz_id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="SET NULL", onupdate="CASCADE"),
        nullable=True,
    )
    report_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("quiz_id", name="uk_reports_quiz_id"),
        Index("idx_reports_user_id", "user_id"),
        Index("idx_reports_created_at", "created_at"),
    )

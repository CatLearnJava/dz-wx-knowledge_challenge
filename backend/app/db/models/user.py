"""users 表 ORM 模型。

字段与 backend/sql/init_postgres.sql 中 users 的 DDL 一一对应。
表已由 DDL 脚本创建（Docker 首次启动或手工执行），应用运行期不做 create_all。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Identity,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    openid: Mapped[str] = mapped_column(String(64), nullable=False)
    # 内部账号登录名/密码哈希（仅内部账号使用；微信登录用户这两列为 NULL）
    username: Mapped[str | None] = mapped_column(String(64), nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    nickname: Mapped[str] = mapped_column(
        String(100), nullable=False, server_default="学习者"
    )
    avatar_url: Mapped[str] = mapped_column(
        String(500), nullable=False, server_default=""
    )
    total_xp: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="true"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("openid", name="uk_users_openid"),
        UniqueConstraint("username", name="uk_users_username"),
    )

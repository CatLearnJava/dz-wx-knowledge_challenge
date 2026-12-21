"""用户模块对外响应模型。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class UserInfo(BaseModel):
    """小程序用户资料（不含 openid / password_hash 等敏感字段）。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str | None = None
    nickname: str
    avatar_url: str
    total_xp: int

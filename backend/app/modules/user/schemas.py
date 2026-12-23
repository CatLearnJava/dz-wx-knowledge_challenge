"""用户模块对外响应模型。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator


class UserBrief(BaseModel):
    """登录响应中的用户简要资料（不含 openid / password_hash 等敏感字段）。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str | None = None
    nickname: str
    avatar_url: str
    total_xp: int


class UserInfo(UserBrief):
    """当前用户资料（含闯关统计；统计仅计已完成且已生成报告的记录）。"""

    quiz_count: int = 0
    correct_count: int = 0
    average_accuracy: int = 0


class UserProfileUpdateRequest(BaseModel):
    """更新当前用户资料：仅传需要修改的字段，未传字段不变。"""

    nickname: str | None = Field(default=None, max_length=100)
    avatar_url: str | None = Field(default=None, max_length=500)

    @field_validator("nickname")
    @classmethod
    def normalize_nickname(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("昵称不能为空")
        return trimmed

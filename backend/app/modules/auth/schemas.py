"""登录模块请求/响应模型（小程序微信登录、内部账号 mock 登录与后台管理员登录）。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.modules.user.schemas import UserBrief


class MockLoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class WechatLoginRequest(BaseModel):
    code: str = Field(min_length=1, max_length=256, description="uni.login 返回的微信 code")


class UserMockLoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserBrief


class UserWechatLoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserBrief


class AdminInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str


class AdminMockLoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    admin: AdminInfo

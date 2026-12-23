"""登录路由：小程序用户与 Web 后台管理员 mock 登录（互相独立）。"""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ApiResponse, ErrorResponse
from app.db.session import get_db
from app.modules.auth import service
from app.modules.auth.schemas import (
    AdminMockLoginResponse,
    MockLoginRequest,
    UserMockLoginResponse,
    UserWechatLoginResponse,
    WechatLoginRequest,
)

router = APIRouter(prefix="/auth", tags=["auth"])
admin_auth_router = APIRouter(prefix="/admin/auth", tags=["admin-auth"])


@router.post(
    "/wechat-login",
    response_model=ApiResponse[UserWechatLoginResponse],
    summary="小程序微信登录",
    description=(
        "使用小程序 `uni.login` 返回的 `code` 换取微信 `openid`，按 openid 查找或创建用户并签发 JWT。\n\n"
        "- 未配置 `WECHAT_APP_ID` / `WECHAT_APP_SECRET` 返回 HTTP 401 / code 4010「微信登录未配置」；\n"
        "- 微信接口异常、响应无效或缺少 openid 返回 HTTP 401 / code 4010；账号已停用返回 HTTP 401 / code 4010；\n"
        "- 成功返回 JWT（`aud=miniapp`，载荷含 `user_id`）与用户基础资料，不返回 openid 等敏感字段。"
    ),
    responses={
        401: {"model": ErrorResponse, "description": "微信登录未配置、微信接口失败或账号已停用"},
    },
)
async def wechat_login(
    req: WechatLoginRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ApiResponse[UserWechatLoginResponse]:
    result = await service.wechat_login_user(db, req.code)
    return ApiResponse[UserWechatLoginResponse].success(data=result)


@router.post(
    "/mock-login",
    response_model=ApiResponse[UserMockLoginResponse],
    summary="小程序用户 mock 登录（仅开发环境）",
    description=(
        "使用内部预置的小程序学员账号（`users` 表，用户名 + 密码）登录，不提供注册接口。\n\n"
        "- 仅当 `MOCK_LOGIN_ENABLED=true` 且 `APP_ENV != production` 时开放，否则返回 HTTP 403 / code 4030；\n"
        "- 用户名或密码错误返回 HTTP 401 / code 4010「用户名或密码错误」；账号已停用返回 HTTP 401 / code 4010；\n"
        "- 成功返回 JWT（`aud=miniapp`，载荷含 `user_id`）与用户基础资料。"
    ),
    responses={
        401: {"model": ErrorResponse, "description": "用户名或密码错误，或账号已停用"},
        403: {"model": ErrorResponse, "description": "当前环境未开启测试登录"},
    },
)
async def user_mock_login(
    req: MockLoginRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ApiResponse[UserMockLoginResponse]:
    result = await service.mock_login_user(db, req.username, req.password)
    return ApiResponse[UserMockLoginResponse].success(data=result)


@admin_auth_router.post(
    "/mock-login",
    response_model=ApiResponse[AdminMockLoginResponse],
    summary="Web 后台管理员 mock 登录（仅开发环境）",
    description=(
        "使用 `admin_users` 表中的内部管理员账号登录 Web 后台管理端，不提供注册接口。\n\n"
        "- 仅当 `MOCK_LOGIN_ENABLED=true` 且 `APP_ENV != production` 时开放，否则返回 HTTP 403 / code 4030；\n"
        "- 用户名或密码错误返回 HTTP 401 / code 4010「用户名或密码错误」；账号已停用返回 HTTP 401 / code 4010；\n"
        "- 成功返回 JWT（`aud=admin`，载荷含 `admin_id`）与管理员摘要信息。管理员 token 不能访问小程序用户接口。"
    ),
    responses={
        401: {"model": ErrorResponse, "description": "用户名或密码错误，或账号已停用"},
        403: {"model": ErrorResponse, "description": "当前环境未开启测试登录"},
    },
)
async def admin_mock_login(
    req: MockLoginRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ApiResponse[AdminMockLoginResponse]:
    result = await service.mock_login_admin(db, req.username, req.password)
    return ApiResponse[AdminMockLoginResponse].success(data=result)

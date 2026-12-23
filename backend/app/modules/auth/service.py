"""登录服务：开发环境内部账号 mock 登录（不提供注册）。

登录仅查询预置账号（users / admin_users），失败文案统一为“用户名或密码错误”，
且绝不记录密码或哈希；token 按 aud 区分小程序用户与 Web 后台管理员。
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.common.auth import create_admin_token, create_user_token
from app.common.exceptions import AuthenticationError, PermissionDeniedError
from app.common.security import verify_password
from app.core.config import get_settings
from app.core.logging import get_logger
from app.modules.admin import repository as admin_repository
from app.modules.auth.schemas import (
    AdminInfo,
    AdminMockLoginResponse,
    UserMockLoginResponse,
)
from app.modules.user import repository as user_repository
from app.modules.user.schemas import UserBrief

logger = get_logger(__name__)

_LOGIN_FAILED_MESSAGE = "用户名或密码错误"


def _ensure_mock_login_enabled() -> None:
    """mock 登录受配置开关与非生产环境双重限制。"""
    settings = get_settings()
    if not settings.mock_login_enabled or settings.app_env.lower() == "production":
        raise PermissionDeniedError("当前环境未开启测试登录")


async def mock_login_user(
    session: AsyncSession, username: str, password: str
) -> UserMockLoginResponse:
    _ensure_mock_login_enabled()
    user = await user_repository.find_user_by_username(session, username)
    if (
        user is None
        or not user.password_hash
        or not verify_password(password, user.password_hash)
    ):
        logger.warning("小程序用户 mock 登录失败：username=%s", username)
        raise AuthenticationError(_LOGIN_FAILED_MESSAGE)
    if not user.is_active:
        raise AuthenticationError("账号已停用，请联系管理员")

    settings = get_settings()
    token = create_user_token(user.id)
    logger.info("小程序用户 mock 登录成功：user_id=%s", user.id)
    return UserMockLoginResponse(
        access_token=token,
        expires_in=settings.jwt_expire_minutes * 60,
        user=UserBrief.model_validate(user),
    )


async def mock_login_admin(
    session: AsyncSession, username: str, password: str
) -> AdminMockLoginResponse:
    _ensure_mock_login_enabled()
    admin = await admin_repository.find_admin_by_username(session, username)
    if admin is None or not verify_password(password, admin.password_hash):
        logger.warning("后台管理员 mock 登录失败：username=%s", username)
        raise AuthenticationError(_LOGIN_FAILED_MESSAGE)
    if not admin.is_active:
        raise AuthenticationError("账号已停用，请联系管理员")

    settings = get_settings()
    token = create_admin_token(admin.id)
    logger.info("后台管理员 mock 登录成功：admin_id=%s", admin.id)
    return AdminMockLoginResponse(
        access_token=token,
        expires_in=settings.jwt_expire_minutes * 60,
        admin=AdminInfo.model_validate(admin),
    )

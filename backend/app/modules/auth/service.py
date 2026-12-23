"""登录服务：小程序微信登录与开发环境内部账号 mock 登录。

微信登录用 code 换取 openid 后查/建用户并签发 token；mock 登录仅查询预置账号（users / admin_users），
失败文案统一为“用户名或密码错误”，且绝不记录密码、哈希、微信密钥或完整 code。
"""

from __future__ import annotations

import httpx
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
    UserWechatLoginResponse,
)
from app.modules.user import repository as user_repository
from app.modules.user.schemas import UserBrief

logger = get_logger(__name__)

_LOGIN_FAILED_MESSAGE = "用户名或密码错误"
WX_CODE2SESSION_URL = "https://api.weixin.qq.com/sns/jscode2session"


async def wx_code_to_openid(code: str) -> str:
    """调用微信 jscode2session 将临时 code 换取 openid。"""
    settings = get_settings()
    if not settings.wechat_app_id or not settings.wechat_app_secret:
        raise AuthenticationError("微信登录未配置")

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(
                WX_CODE2SESSION_URL,
                params={
                    "appid": settings.wechat_app_id,
                    "secret": settings.wechat_app_secret,
                    "js_code": code,
                    "grant_type": "authorization_code",
                },
            )
            data = resp.json()
    except httpx.HTTPError as exc:
        logger.error("小程序微信登录请求失败：%s", type(exc).__name__)
        raise AuthenticationError("微信登录服务暂时不可用，请稍后重试") from exc
    except ValueError as exc:
        logger.error("小程序微信登录响应解析失败：%s", type(exc).__name__)
        raise AuthenticationError("微信登录失败，请重试") from exc

    openid = data.get("openid") if isinstance(data, dict) else None
    # 预留 session_key 空位：微信 jscode2session 同时返回 session_key（敏感凭证）。
    # 当前不落库、不返回前端、不写日志；后续如需解密手机号/用户信息时在此接入安全存储。
    session_key: str | None = (
        data["session_key"]
        if isinstance(data, dict) and isinstance(data.get("session_key"), str)
        else None
    )
    _ = session_key

    if not isinstance(openid, str) or not openid:
        errcode = data.get("errcode") if isinstance(data, dict) else None
        errmsg = data.get("errmsg") if isinstance(data, dict) else None
        logger.error(
            "小程序微信登录失败：errcode=%s errmsg=%s appid=%s",
            errcode,
            errmsg,
            settings.wechat_app_id,
        )
        raise AuthenticationError("微信登录失败，请重试")
    return openid


async def wechat_login_user(
    session: AsyncSession, code: str
) -> UserWechatLoginResponse:
    """微信登录：code -> openid -> 查/建用户 -> JWT。"""
    openid = await wx_code_to_openid(code)
    # 原子 find-or-create，避免并发登录时先查后插产生重复 openid 或唯一约束异常
    user = await user_repository.find_or_create_user_by_openid(session, openid)
    if not user.is_active:
        raise AuthenticationError("账号已停用，请联系管理员")

    settings = get_settings()
    token = create_user_token(user.id)
    logger.info("小程序用户微信登录成功：user_id=%s", user.id)
    return UserWechatLoginResponse(
        access_token=token,
        expires_in=settings.jwt_expire_minutes * 60,
        user=UserBrief.model_validate(user),
    )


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

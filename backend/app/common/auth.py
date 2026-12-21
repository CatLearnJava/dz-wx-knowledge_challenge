"""JWT 鉴权公共模块：签发、解析与领域鉴权依赖。

- 小程序用户 token：aud="miniapp"，载荷含 user_id；
- Web 后台管理员 token：aud="admin"，载荷含 admin_id；
- 两类 token 共用 jwt_secret，但通过 aud 严格隔离，互不通用。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Annotated, Optional

import jwt
from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.exceptions import AuthenticationError
from app.core.config import get_settings
from app.core.request_context import set_user_id
from app.db.models import AdminUser, User
from app.db.session import get_db
from app.modules.admin import repository as admin_repository
from app.modules.user import repository as user_repository

ALGORITHM = "HS256"
AUD_MINIAPP = "miniapp"
AUD_ADMIN = "admin"


def _encode_token(subject_id: int, audience: str, id_claim: str) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        id_claim: subject_id,
        "aud": audience,
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def create_user_token(user_id: int) -> str:
    """签发小程序用户 token（aud=miniapp）。"""
    return _encode_token(user_id, AUD_MINIAPP, "user_id")


def create_admin_token(admin_id: int) -> str:
    """签发 Web 后台管理员 token（aud=admin）。"""
    return _encode_token(admin_id, AUD_ADMIN, "admin_id")


def decode_token(token: str) -> dict:
    """解析 JWT token，失败时抛出 AuthenticationError。

    关闭 PyJWT 内置 aud 校验，由各鉴权依赖自行校验 audience，
    以兼容不带 aud 的历史 token（仅用于可选登录态解析）。
    """
    try:
        return jwt.decode(
            token,
            get_settings().jwt_secret,
            algorithms=[ALGORITHM],
            options={"verify_aud": False},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("登录已过期，请重新登录") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("无效的登录凭证") from exc


def _extract_token(request: Request) -> Optional[str]:
    """从请求头 Authorization: Bearer <token> 中提取 token。"""
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header[7:]
    return None


def _is_valid_int_id(value: object) -> bool:
    # bool 是 int 子类，显式排除，避免 True/False 被当成 ID
    return isinstance(value, int) and not isinstance(value, bool)


async def get_optional_user(request: Request) -> Optional[int]:
    """可选鉴权依赖：返回 user_id 或 None，不抛异常。

    无 token、无效/过期 token、payload 缺少合法 user_id、
    或 audience 明确非小程序（如管理员 token）均视为游客。
    """
    token = _extract_token(request)
    if not token:
        return None
    try:
        payload = decode_token(token)
    except AuthenticationError:
        return None
    aud = payload.get("aud")
    if aud is not None and aud != AUD_MINIAPP:
        return None
    user_id = payload.get("user_id")
    if not _is_valid_int_id(user_id):
        return None
    # 写入请求上下文，后续日志自动带上 user_id
    set_user_id(str(user_id))
    return user_id


async def get_current_user(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    """小程序用户强鉴权：要求 aud=miniapp 且在 users 表中存在且启用。"""
    token = _extract_token(request)
    if not token:
        raise AuthenticationError()
    payload = decode_token(token)
    if payload.get("aud") != AUD_MINIAPP:
        raise AuthenticationError("无效的登录凭证")
    user_id = payload.get("user_id")
    if not _is_valid_int_id(user_id):
        raise AuthenticationError("无效的登录凭证")
    user = await user_repository.get_user_by_id(db, user_id)
    if user is None or not user.is_active:
        raise AuthenticationError("账号不存在或已停用")
    set_user_id(str(user.id))
    return user


async def get_current_admin(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AdminUser:
    """后台管理员强鉴权：要求 aud=admin 且在 admin_users 表中存在且启用。"""
    token = _extract_token(request)
    if not token:
        raise AuthenticationError()
    payload = decode_token(token)
    if payload.get("aud") != AUD_ADMIN:
        raise AuthenticationError("无效的登录凭证")
    admin_id = payload.get("admin_id")
    if not _is_valid_int_id(admin_id):
        raise AuthenticationError("无效的登录凭证")
    admin = await admin_repository.get_admin_by_id(db, admin_id)
    if admin is None or not admin.is_active:
        raise AuthenticationError("账号不存在或已停用")
    set_user_id(f"admin:{admin.id}")
    return admin

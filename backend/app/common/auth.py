"""JWT 鉴权公共模块（T02 仅需可选登录态解析，登录/签发在后续切片）。"""

from typing import Optional

import jwt
from fastapi import Request

from app.common.exceptions import AuthenticationError
from app.core.config import get_settings
from app.core.request_context import set_user_id

ALGORITHM = "HS256"


def decode_token(token: str) -> dict:
    """解析 JWT token，失败时抛出 AuthenticationError。"""
    try:
        return jwt.decode(token, get_settings().jwt_secret, algorithms=[ALGORITHM])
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


async def get_optional_user(request: Request) -> Optional[int]:
    """可选鉴权依赖：返回 user_id 或 None，不抛异常。

    无 token、无效/过期 token、payload 缺少合法 user_id 均视为游客。
    """
    token = _extract_token(request)
    if not token:
        return None
    try:
        payload = decode_token(token)
    except AuthenticationError:
        return None
    user_id = payload.get("user_id")
    # bool 是 int 子类，显式排除，避免 True/False 被当成用户 ID
    if not isinstance(user_id, int) or isinstance(user_id, bool):
        return None
    # 写入请求上下文，后续日志自动带上 user_id
    set_user_id(str(user_id))
    return user_id

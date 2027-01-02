"""用户模块业务逻辑：头像上传至 COS 并更新资料。"""

from __future__ import annotations

import uuid

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.exceptions import BadRequestError, StorageError
from app.core.config import get_settings
from app.core.logging import get_logger
from app.modules.storage.cos import upload_bytes
from app.modules.user import repository as user_repository

logger = get_logger(__name__)

_AVATAR_MAX_SIZE_BYTES = 5 * 1024 * 1024
_AVATAR_TYPE_ERROR_MESSAGE = "头像仅支持 JPG、PNG、WEBP 图片"


def _detect_avatar_image_type(data: bytes) -> tuple[str, str] | None:
    """根据文件头识别头像图片类型，返回 (扩展名, Content-Type)。"""
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg", "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png", "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp", "image/webp"
    return None


async def upload_avatar(
    session: AsyncSession,
    user_id: int,
    upload_file: UploadFile,
) -> str:
    """校验头像图片、上传 COS 并把永久 URL 写回用户资料。"""
    data = await upload_file.read(_AVATAR_MAX_SIZE_BYTES + 1)
    if not data:
        raise BadRequestError("头像文件不能为空")
    if len(data) > _AVATAR_MAX_SIZE_BYTES:
        raise BadRequestError("头像图片大小不能超过 5MB")

    detected = _detect_avatar_image_type(data)
    if detected is None:
        raise BadRequestError(_AVATAR_TYPE_ERROR_MESSAGE)
    extension, content_type = detected

    settings = get_settings()
    prefix = settings.cos_avatar_prefix.strip().strip("/") or "avatars"
    key = f"{prefix}/{user_id}/{uuid.uuid4().hex}.{extension}"
    try:
        avatar_url = await upload_bytes(data, key, content_type)
    except Exception as exc:
        logger.error("头像上传 COS 失败：user_id=%s error=%s", user_id, exc)
        raise StorageError("头像上传失败，请稍后重试") from exc

    await user_repository.update_user_profile(session, user_id, None, avatar_url)
    logger.info("用户头像更新成功：user_id=%s key=%s", user_id, key)
    return avatar_url

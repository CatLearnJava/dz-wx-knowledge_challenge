"""腾讯云 COS 对象存储通用封装。

- 仅后端持有密钥并上传文件，前端只使用上传后返回的公网 URL；
- COS SDK 为同步阻塞调用，统一通过 ``asyncio.to_thread`` 放到线程池执行；
- 存储桶按「公有读、私有写」配置，返回的默认域名或自定义域名可直接访问。
"""

from __future__ import annotations

import asyncio
from functools import lru_cache

from qcloud_cos import CosConfig, CosS3Client

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


def is_cos_configured() -> bool:
    """判断 COS 必填配置是否齐全。"""
    settings = get_settings()
    return all(
        (
            settings.cos_secret_id.strip(),
            settings.cos_secret_key.strip(),
            settings.cos_region.strip(),
            settings.cos_bucket.strip(),
        )
    )


@lru_cache(maxsize=8)
def _get_cos_client(region: str, secret_id: str, secret_key: str) -> CosS3Client:
    config = CosConfig(
        Region=region,
        SecretId=secret_id,
        SecretKey=secret_key,
        Scheme="https",
    )
    return CosS3Client(config)


def _put_object_sync(data: bytes, key: str, content_type: str) -> None:
    settings = get_settings()
    client = _get_cos_client(
        settings.cos_region.strip(),
        settings.cos_secret_id.strip(),
        settings.cos_secret_key.strip(),
    )
    client.put_object(
        Bucket=settings.cos_bucket.strip(),
        Body=data,
        Key=key,
        ContentType=content_type,
    )


def build_public_url(key: str) -> str:
    """按配置的自定义域名或 COS 默认域名拼接公网访问 URL。"""
    settings = get_settings()
    normalized_key = key.lstrip("/")
    domain = settings.cos_domain.strip().rstrip("/")
    if domain:
        if domain.startswith("http://") or domain.startswith("https://"):
            base = domain
        else:
            base = f"https://{domain}"
        return f"{base}/{normalized_key}"
    bucket = settings.cos_bucket.strip()
    region = settings.cos_region.strip()
    return f"https://{bucket}.cos.{region}.myqcloud.com/{normalized_key}"


async def upload_bytes(
    data: bytes,
    key: str,
    content_type: str = "application/octet-stream",
) -> str:
    """上传字节流到 COS 并返回公网访问 URL；配置缺失或上传失败时抛 RuntimeError。"""
    if not is_cos_configured():
        raise RuntimeError("COS 未配置，无法上传文件")
    if not key or key.startswith("/"):
        key = key.lstrip("/")
    if not key:
        raise RuntimeError("COS 对象 Key 不能为空")

    await asyncio.to_thread(_put_object_sync, data, key, content_type)
    url = build_public_url(key)
    logger.info("COS 上传成功：key=%s size=%s", key, len(data))
    return url

"""COS 对象存储通用封装单元测试。"""

from __future__ import annotations

import pytest

from app.core.config import settings
from app.modules.storage import cos


def test_build_public_url_uses_default_domain(monkeypatch) -> None:
    monkeypatch.setattr(settings, "cos_domain", "")
    monkeypatch.setattr(settings, "cos_bucket", "mybucket-1250000000")
    monkeypatch.setattr(settings, "cos_region", "ap-guangzhou")

    assert (
        cos.build_public_url("avatars/1/a.png")
        == "https://mybucket-1250000000.cos.ap-guangzhou.myqcloud.com/avatars/1/a.png"
    )


def test_build_public_url_uses_custom_domain(monkeypatch) -> None:
    monkeypatch.setattr(settings, "cos_domain", "img.example.com")
    monkeypatch.setattr(settings, "cos_bucket", "mybucket-1250000000")
    monkeypatch.setattr(settings, "cos_region", "ap-guangzhou")

    assert (
        cos.build_public_url("/avatars/1/a.png")
        == "https://img.example.com/avatars/1/a.png"
    )


async def test_upload_bytes_requires_complete_config(monkeypatch) -> None:
    monkeypatch.setattr(settings, "cos_secret_id", "")
    monkeypatch.setattr(settings, "cos_secret_key", "")
    monkeypatch.setattr(settings, "cos_region", "")
    monkeypatch.setattr(settings, "cos_bucket", "")

    with pytest.raises(RuntimeError, match="COS 未配置"):
        await cos.upload_bytes(b"data", "avatars/1/a.png", "image/png")


async def test_upload_bytes_uploads_and_returns_url(monkeypatch) -> None:
    monkeypatch.setattr(settings, "cos_secret_id", "secret-id")
    monkeypatch.setattr(settings, "cos_secret_key", "secret-key")
    monkeypatch.setattr(settings, "cos_region", "ap-guangzhou")
    monkeypatch.setattr(settings, "cos_bucket", "mybucket-1250000000")
    monkeypatch.setattr(settings, "cos_domain", "")

    captured: dict[str, object] = {}

    def fake_put_object_sync(data: bytes, key: str, content_type: str) -> None:
        captured["data"] = data
        captured["key"] = key
        captured["content_type"] = content_type

    monkeypatch.setattr(cos, "_put_object_sync", fake_put_object_sync)

    url = await cos.upload_bytes(
        b"png-bytes", "avatars/1/avatar.png", "image/png"
    )

    assert url == (
        "https://mybucket-1250000000.cos.ap-guangzhou.myqcloud.com/"
        "avatars/1/avatar.png"
    )
    assert captured == {
        "data": b"png-bytes",
        "key": "avatars/1/avatar.png",
        "content_type": "image/png",
    }

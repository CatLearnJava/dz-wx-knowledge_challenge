"""头像上传接口测试：POST /api/v1/users/me/avatar。"""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.common.auth import create_user_token
from app.core.config import settings
from app.db.models import User
from app.db.session import get_db
from app.main import app
from app.modules.user import service as user_service

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def auth_header(user_id: int) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_user_token(user_id)}"}


async def make_user(db_session, *, openid: str = "avatar-user") -> User:
    user = User(openid=openid, nickname="头像用户", avatar_url="")
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest.fixture
async def client(db_session):
    async def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c
    app.dependency_overrides.clear()


async def test_upload_avatar_uploads_to_cos_and_persists_url(
    client, db_session, monkeypatch
) -> None:
    user = await make_user(db_session)
    captured: dict[str, object] = {}

    async def fake_upload_bytes(data: bytes, key: str, content_type: str) -> str:
        captured["data"] = data
        captured["key"] = key
        captured["content_type"] = content_type
        return f"https://cos.example.com/{key}"

    monkeypatch.setattr(user_service, "upload_bytes", fake_upload_bytes)
    monkeypatch.setattr(settings, "cos_avatar_prefix", "avatars/")

    response = await client.post(
        "/api/v1/users/me/avatar",
        headers=auth_header(user.id),
        files={"file": ("avatar.png", PNG_BYTES, "image/png")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 0
    avatar_url = body["data"]["avatar_url"]
    assert avatar_url.startswith(f"https://cos.example.com/avatars/{user.id}/")
    assert avatar_url.endswith(".png")
    assert captured["data"] == PNG_BYTES
    assert captured["content_type"] == "image/png"
    assert str(captured["key"]).startswith(f"avatars/{user.id}/")

    stored = (
        await db_session.execute(select(User).where(User.id == user.id))
    ).scalar_one()
    assert stored.avatar_url == avatar_url


async def test_upload_avatar_rejects_unsupported_file(
    client, db_session, monkeypatch
) -> None:
    user = await make_user(db_session, openid="avatar-invalid")
    monkeypatch.setattr(
        user_service,
        "upload_bytes",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("不应调用上传")),
    )

    response = await client.post(
        "/api/v1/users/me/avatar",
        headers=auth_header(user.id),
        files={"file": ("avatar.txt", b"plain text", "text/plain")},
    )

    assert response.status_code == 400
    body = response.json()
    assert body["code"] == 4000
    assert "JPG" in body["message"]

    stored = (
        await db_session.execute(select(User).where(User.id == user.id))
    ).scalar_one()
    assert stored.avatar_url == ""


async def test_upload_avatar_rejects_empty_file(client, db_session) -> None:
    user = await make_user(db_session, openid="avatar-empty")

    response = await client.post(
        "/api/v1/users/me/avatar",
        headers=auth_header(user.id),
        files={"file": ("avatar.png", b"", "image/png")},
    )

    assert response.status_code == 400
    assert response.json()["message"] == "头像文件不能为空"


async def test_upload_avatar_rejects_oversized_file(
    client, db_session, monkeypatch
) -> None:
    user = await make_user(db_session, openid="avatar-large")
    monkeypatch.setattr(user_service, "_AVATAR_MAX_SIZE_BYTES", 8)

    response = await client.post(
        "/api/v1/users/me/avatar",
        headers=auth_header(user.id),
        files={"file": ("avatar.png", PNG_BYTES, "image/png")},
    )

    assert response.status_code == 400
    assert "5MB" in response.json()["message"]


async def test_upload_avatar_returns_storage_error_when_cos_fails(
    client, db_session, monkeypatch
) -> None:
    user = await make_user(db_session, openid="avatar-cos-fail")

    async def fail_upload(*args, **kwargs):
        raise RuntimeError("cos down")

    monkeypatch.setattr(user_service, "upload_bytes", fail_upload)

    response = await client.post(
        "/api/v1/users/me/avatar",
        headers=auth_header(user.id),
        files={"file": ("avatar.png", PNG_BYTES, "image/png")},
    )

    assert response.status_code == 500
    body = response.json()
    assert body["code"] == 5000
    assert body["message"] == "头像上传失败，请稍后重试"

    stored = (
        await db_session.execute(select(User).where(User.id == user.id))
    ).scalar_one()
    assert stored.avatar_url == ""


async def test_upload_avatar_requires_login(client) -> None:
    response = await client.post(
        "/api/v1/users/me/avatar",
        files={"file": ("avatar.png", PNG_BYTES, "image/png")},
    )
    assert response.status_code == 401

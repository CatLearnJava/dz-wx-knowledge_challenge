"""内部账号 mock 登录与 JWT aud 隔离集成测试（真实测试库）。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
import pytest
from httpx import ASGITransport, AsyncClient
from starlette.requests import Request

from app.common.auth import (
    AUD_ADMIN,
    AUD_MINIAPP,
    create_admin_token,
    create_user_token,
    decode_token,
    get_optional_user,
)
from app.common.security import hash_password, verify_password
from app.core.config import settings
from app.db.models import AdminUser, User
from app.db.session import get_db
from app.main import app


def assert_error_response(
    response, *, status_code: int, code: int, message: str | None = None
) -> None:
    assert response.status_code == status_code
    body = response.json()
    assert body["code"] == code
    if message is not None:
        assert body["message"] == message
    assert body["trace_id"] == response.headers["x-trace-id"]


async def make_user(
    db_session,
    *,
    username: str = "student",
    password: str = "student123",
    is_active: bool = True,
) -> User:
    user = User(
        openid=f"openid-{username}",
        username=username,
        password_hash=hash_password(password),
        nickname="测试学员",
        is_active=is_active,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


async def make_admin(
    db_session,
    *,
    username: str = "admin",
    password: str = "admin123",
    is_active: bool = True,
) -> AdminUser:
    admin = AdminUser(
        username=username,
        password_hash=hash_password(password),
        is_active=is_active,
    )
    db_session.add(admin)
    await db_session.commit()
    await db_session.refresh(admin)
    return admin


def make_legacy_token(payload: dict, expires_delta: timedelta) -> str:
    data = {**payload, "exp": datetime.now(timezone.utc) + expires_delta}
    return jwt.encode(data, settings.jwt_secret, algorithm="HS256")


def make_request(token: str) -> Request:
    raw_headers = [
        (b"authorization", f"Bearer {token}".encode("latin-1")),
    ]
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/v1/users/me",
            "headers": raw_headers,
        }
    )


@pytest.fixture
async def client(db_session):
    async def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c
    app.dependency_overrides.clear()


# ---- 密码哈希与 token 签发 ----


def test_password_hash_and_verify():
    hashed = hash_password("student123")
    assert hashed != "student123"
    assert verify_password("student123", hashed) is True
    assert verify_password("wrong", hashed) is False
    assert verify_password("student123", "not-a-bcrypt-hash") is False


def test_create_tokens_carry_audience_and_subject_claim():
    user_token = create_user_token(7)
    user_payload = decode_token(user_token)
    assert user_payload["aud"] == AUD_MINIAPP
    assert user_payload["user_id"] == 7
    assert "admin_id" not in user_payload
    assert user_payload["exp"] > user_payload["iat"]

    admin_token = create_admin_token(3)
    admin_payload = decode_token(admin_token)
    assert admin_payload["aud"] == AUD_ADMIN
    assert admin_payload["admin_id"] == 3
    assert "user_id" not in admin_payload


async def test_get_optional_user_rejects_admin_token():
    admin_token = create_admin_token(1)
    assert await get_optional_user(make_request(admin_token)) is None


# ---- mock 登录开关 ----


async def test_mock_login_disabled_by_default(client, db_session, monkeypatch):
    await make_user(db_session)
    monkeypatch.setattr(settings, "mock_login_enabled", False)

    response = await client.post(
        "/api/v1/auth/mock-login",
        json={"username": "student", "password": "student123"},
    )
    assert_error_response(
        response, status_code=403, code=4030, message="当前环境未开启测试登录"
    )

    response = await client.post(
        "/api/v1/admin/auth/mock-login",
        json={"username": "admin", "password": "admin123"},
    )
    assert_error_response(
        response, status_code=403, code=4030, message="当前环境未开启测试登录"
    )


async def test_mock_login_blocked_in_production_even_if_enabled(
    client, db_session, monkeypatch
):
    await make_user(db_session)
    monkeypatch.setattr(settings, "mock_login_enabled", True)
    monkeypatch.setattr(settings, "app_env", "production")

    response = await client.post(
        "/api/v1/auth/mock-login",
        json={"username": "student", "password": "student123"},
    )
    assert_error_response(response, status_code=403, code=4030)


# ---- 小程序用户登录与 /users/me ----


async def test_user_mock_login_success_and_me(client, db_session, monkeypatch):
    user = await make_user(db_session)
    monkeypatch.setattr(settings, "mock_login_enabled", True)

    response = await client.post(
        "/api/v1/auth/mock-login",
        json={"username": "student", "password": "student123"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 0
    data = body["data"]
    assert set(data.keys()) == {"access_token", "token_type", "expires_in", "user"}
    assert data["token_type"] == "bearer"
    assert data["expires_in"] == settings.jwt_expire_minutes * 60
    assert data["user"] == {
        "id": user.id,
        "username": "student",
        "nickname": "测试学员",
        "avatar_url": "",
        "total_xp": 0,
    }
    assert user.password_hash not in response.text

    payload = decode_token(data["access_token"])
    assert payload["aud"] == AUD_MINIAPP
    assert payload["user_id"] == user.id

    me_response = await client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {data['access_token']}"},
    )
    assert me_response.status_code == 200
    assert me_response.json()["data"]["id"] == user.id
    assert "password_hash" not in me_response.text


@pytest.mark.parametrize(
    ("username", "password"),
    [
        ("student", "wrong-password"),
        ("unknown", "student123"),
    ],
)
async def test_user_mock_login_generic_failure(
    client, db_session, monkeypatch, username, password
):
    await make_user(db_session)
    monkeypatch.setattr(settings, "mock_login_enabled", True)

    response = await client.post(
        "/api/v1/auth/mock-login",
        json={"username": username, "password": password},
    )
    assert_error_response(
        response, status_code=401, code=4010, message="用户名或密码错误"
    )


async def test_user_mock_login_inactive_rejected(client, db_session, monkeypatch):
    await make_user(db_session, is_active=False)
    monkeypatch.setattr(settings, "mock_login_enabled", True)

    response = await client.post(
        "/api/v1/auth/mock-login",
        json={"username": "student", "password": "student123"},
    )
    assert_error_response(
        response, status_code=401, code=4010, message="账号已停用，请联系管理员"
    )


async def test_users_me_requires_token(client, db_session):
    response = await client.get("/api/v1/users/me")
    assert_error_response(response, status_code=401, code=4010)


async def test_users_me_rejects_expired_and_invalid_tokens(client, db_session):
    expired = make_legacy_token(
        {"user_id": 1, "aud": AUD_MINIAPP}, timedelta(minutes=-1)
    )
    response = await client.get(
        "/api/v1/users/me", headers={"Authorization": f"Bearer {expired}"}
    )
    assert_error_response(
        response, status_code=401, code=4010, message="登录已过期，请重新登录"
    )

    response = await client.get(
        "/api/v1/users/me", headers={"Authorization": "Bearer not-a-token"}
    )
    assert_error_response(
        response, status_code=401, code=4010, message="无效的登录凭证"
    )


async def test_users_me_rejects_token_without_audience(client, db_session):
    token = make_legacy_token({"user_id": 1}, timedelta(minutes=30))
    response = await client.get(
        "/api/v1/users/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert_error_response(
        response, status_code=401, code=4010, message="无效的登录凭证"
    )


async def test_users_me_rejects_missing_or_inactive_user(client, db_session):
    missing_token = create_user_token(999999)
    response = await client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {missing_token}"},
    )
    assert_error_response(
        response, status_code=401, code=4010, message="账号不存在或已停用"
    )

    inactive = await make_user(db_session, is_active=False)
    inactive_token = create_user_token(inactive.id)
    response = await client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {inactive_token}"},
    )
    assert_error_response(
        response, status_code=401, code=4010, message="账号不存在或已停用"
    )


async def test_users_me_rejects_admin_token(client, db_session, monkeypatch):
    admin = await make_admin(db_session)
    admin_token = create_admin_token(admin.id)

    response = await client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert_error_response(
        response, status_code=401, code=4010, message="无效的登录凭证"
    )


# ---- 后台管理员登录与 /admin/ping ----


async def test_admin_mock_login_success_and_ping(client, db_session, monkeypatch):
    admin = await make_admin(db_session)
    monkeypatch.setattr(settings, "mock_login_enabled", True)

    response = await client.post(
        "/api/v1/admin/auth/mock-login",
        json={"username": "admin", "password": "admin123"},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert set(data.keys()) == {"access_token", "token_type", "expires_in", "admin"}
    assert data["token_type"] == "bearer"
    assert data["expires_in"] == settings.jwt_expire_minutes * 60
    assert data["admin"] == {"id": admin.id, "username": "admin"}
    assert admin.password_hash not in response.text

    payload = decode_token(data["access_token"])
    assert payload["aud"] == AUD_ADMIN
    assert payload["admin_id"] == admin.id

    ping_response = await client.get(
        "/api/v1/admin/ping",
        headers={"Authorization": f"Bearer {data['access_token']}"},
    )
    assert ping_response.status_code == 200
    assert ping_response.json()["data"] == {
        "message": "pong",
        "admin_id": admin.id,
        "username": "admin",
    }


@pytest.mark.parametrize(
    ("username", "password"),
    [
        ("admin", "wrong-password"),
        ("unknown", "admin123"),
    ],
)
async def test_admin_mock_login_generic_failure(
    client, db_session, monkeypatch, username, password
):
    await make_admin(db_session)
    monkeypatch.setattr(settings, "mock_login_enabled", True)

    response = await client.post(
        "/api/v1/admin/auth/mock-login",
        json={"username": username, "password": password},
    )
    assert_error_response(
        response, status_code=401, code=4010, message="用户名或密码错误"
    )


async def test_admin_mock_login_inactive_rejected(client, db_session, monkeypatch):
    await make_admin(db_session, is_active=False)
    monkeypatch.setattr(settings, "mock_login_enabled", True)

    response = await client.post(
        "/api/v1/admin/auth/mock-login",
        json={"username": "admin", "password": "admin123"},
    )
    assert_error_response(
        response, status_code=401, code=4010, message="账号已停用，请联系管理员"
    )


async def test_admin_ping_requires_admin_token(client, db_session):
    response = await client.get("/api/v1/admin/ping")
    assert_error_response(response, status_code=401, code=4010)

    user = await make_user(db_session)
    user_token = create_user_token(user.id)
    response = await client.get(
        "/api/v1/admin/ping",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert_error_response(
        response, status_code=401, code=4010, message="无效的登录凭证"
    )


async def test_admin_ping_rejects_inactive_or_missing_admin(client, db_session):
    inactive = await make_admin(db_session, is_active=False)
    token = create_admin_token(inactive.id)
    response = await client.get(
        "/api/v1/admin/ping",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert_error_response(
        response, status_code=401, code=4010, message="账号不存在或已停用"
    )

    missing_token = create_admin_token(999999)
    response = await client.get(
        "/api/v1/admin/ping",
        headers={"Authorization": f"Bearer {missing_token}"},
    )
    assert_error_response(
        response, status_code=401, code=4010, message="账号不存在或已停用"
    )


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"username": "student"},
        {"password": "student123"},
        {"username": "", "password": "student123"},
        {"username": "student", "password": ""},
    ],
)
async def test_mock_login_request_validation_returns_422(
    client, db_session, monkeypatch, payload
):
    monkeypatch.setattr(settings, "mock_login_enabled", True)
    response = await client.post("/api/v1/auth/mock-login", json=payload)
    assert response.status_code == 422
    assert response.json()["code"] == 4220

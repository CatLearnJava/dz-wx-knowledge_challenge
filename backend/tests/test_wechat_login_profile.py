"""T11：微信登录与 PATCH /users/me 资料更新测试。"""

from __future__ import annotations

import asyncio

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.common.auth import AUD_MINIAPP, create_admin_token, create_user_token, decode_token
from app.common.security import hash_password
from app.core.config import settings
from app.db.models import User
from app.db.session import get_db
from app.main import app
from app.modules.auth import service as auth_service


def assert_error_response(
    response, *, status_code: int, code: int, message: str | None = None
) -> None:
    assert response.status_code == status_code
    body = response.json()
    assert body["code"] == code
    if message is not None:
        assert body["message"] == message
    assert body["data"] is None
    assert body["trace_id"] == response.headers["x-trace-id"]


class FakeResponse:
    def __init__(self, payload=None, invalid_json: bool = False) -> None:
        self._payload = payload
        self._invalid_json = invalid_json

    def json(self):
        if self._invalid_json:
            raise ValueError("invalid json")
        return self._payload


class FakeWechatClient:
    last_url: str = ""
    last_params: dict | None = None

    def __init__(self, *, payload=None, invalid_json: bool = False, error=None) -> None:
        self._payload = payload
        self._invalid_json = invalid_json
        self._error = error

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def get(self, url, params=None):
        FakeWechatClient.last_url = url
        FakeWechatClient.last_params = params
        if self._error is not None:
            raise self._error
        return FakeResponse(self._payload, self._invalid_json)


def patch_wechat_client(monkeypatch, **kwargs):
    def _factory(*args, **kwargs_inner):
        return FakeWechatClient(**kwargs)

    monkeypatch.setattr(auth_service.httpx, "AsyncClient", _factory)


async def make_user(
    db_session,
    *,
    openid: str = "wx-openid-existing",
    nickname: str = "已有用户",
    avatar_url: str = "",
    username: str | None = None,
    is_active: bool = True,
) -> User:
    user = User(
        openid=openid,
        username=username,
        nickname=nickname,
        avatar_url=avatar_url,
        is_active=is_active,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


def auth_header(user_id: int) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_user_token(user_id)}"}


@pytest.fixture
async def client(db_session):
    async def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c
    app.dependency_overrides.clear()


# ---- 微信登录 ----


@pytest.mark.parametrize(("app_id", "secret"), [("", ""), ("appid", ""), ("", "secret")])
async def test_wechat_login_missing_config(client, db_session, monkeypatch, app_id, secret):
    monkeypatch.setattr(settings, "wechat_app_id", app_id)
    monkeypatch.setattr(settings, "wechat_app_secret", secret)
    monkeypatch.setattr(settings, "mock_login_enabled", False)

    response = await client.post("/api/v1/auth/wechat-login", json={"code": "code-1"})
    assert_error_response(
        response, status_code=401, code=4010, message="微信登录未配置"
    )


async def test_wechat_login_creates_user_and_returns_usable_token(
    client, db_session, monkeypatch
):
    monkeypatch.setattr(settings, "wechat_app_id", "wx-app-id")
    monkeypatch.setattr(settings, "wechat_app_secret", "wx-app-secret")
    patch_wechat_client(
        monkeypatch, payload={"openid": "wx-openid-new", "session_key": "session-key"}
    )

    response = await client.post(
        "/api/v1/auth/wechat-login", json={"code": "wx-code-new"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 0
    data = body["data"]
    assert set(data.keys()) == {"access_token", "token_type", "expires_in", "user"}
    assert data["token_type"] == "bearer"
    assert data["expires_in"] == settings.jwt_expire_minutes * 60
    assert data["user"]["nickname"] == "学习者"
    assert data["user"]["avatar_url"] == ""
    assert data["user"]["total_xp"] == 0
    assert data["user"]["username"] is None
    assert "openid" not in response.text
    assert "wx-app-secret" not in response.text
    assert "session-key" not in response.text

    assert FakeWechatClient.last_url == auth_service.WX_CODE2SESSION_URL
    assert FakeWechatClient.last_params == {
        "appid": "wx-app-id",
        "secret": "wx-app-secret",
        "js_code": "wx-code-new",
        "grant_type": "authorization_code",
    }

    payload = decode_token(data["access_token"])
    assert payload["aud"] == AUD_MINIAPP
    assert payload["user_id"] == data["user"]["id"]

    count = await db_session.scalar(select(func.count(User.id)))
    assert count == 1
    stored = await db_session.scalar(
        select(User).where(User.openid == "wx-openid-new")
    )
    assert stored is not None
    assert stored.username is None
    assert stored.password_hash is None

    me_response = await client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {data['access_token']}"},
    )
    assert me_response.status_code == 200
    assert me_response.json()["data"]["id"] == data["user"]["id"]

    history_response = await client.get(
        "/api/v1/users/quizzes",
        headers={"Authorization": f"Bearer {data['access_token']}"},
    )
    assert history_response.status_code == 200
    assert history_response.json()["data"]["total"] == 0


async def test_wechat_login_concurrent_same_openid_creates_single_user(
    db_session, monkeypatch
):
    async def fake_code_to_openid(code: str) -> str:
        await asyncio.sleep(0.05)
        return "wx-openid-race"

    monkeypatch.setattr(auth_service, "wx_code_to_openid", fake_code_to_openid)
    source_url = make_url(settings.database_url)
    test_url = source_url.set(database=f"{source_url.database}_test")
    engine = create_async_engine(test_url, future=True)

    async def login_once():
        async with AsyncSession(bind=engine, expire_on_commit=False) as session:
            return await auth_service.wechat_login_user(session, "same-code")

    try:
        results = await asyncio.gather(*(login_once() for _ in range(5)))
        assert len({result.user.id for result in results}) == 1

        async with AsyncSession(bind=engine, expire_on_commit=False) as check_session:
            count = await check_session.scalar(
                select(func.count(User.id)).where(User.openid == "wx-openid-race")
            )
            assert count == 1
    finally:
        await engine.dispose()


async def test_wechat_login_reuses_existing_user(client, db_session, monkeypatch):
    existing = await make_user(
        db_session,
        openid="wx-openid-existing",
        nickname="已有昵称",
        avatar_url="https://example.com/a.png",
    )
    monkeypatch.setattr(settings, "wechat_app_id", "wx-app-id")
    monkeypatch.setattr(settings, "wechat_app_secret", "wx-app-secret")
    patch_wechat_client(monkeypatch, payload={"openid": "wx-openid-existing"})

    response = await client.post("/api/v1/auth/wechat-login", json={"code": "code-2"})
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["user"]["id"] == existing.id
    assert data["user"]["nickname"] == "已有昵称"
    assert data["user"]["avatar_url"] == "https://example.com/a.png"

    count = await db_session.scalar(select(func.count(User.id)))
    assert count == 1


async def test_wechat_login_inactive_user_rejected(client, db_session, monkeypatch):
    await make_user(db_session, openid="wx-openid-inactive", is_active=False)
    monkeypatch.setattr(settings, "wechat_app_id", "wx-app-id")
    monkeypatch.setattr(settings, "wechat_app_secret", "wx-app-secret")
    patch_wechat_client(monkeypatch, payload={"openid": "wx-openid-inactive"})

    response = await client.post("/api/v1/auth/wechat-login", json={"code": "code-3"})
    assert_error_response(
        response, status_code=401, code=4010, message="账号已停用，请联系管理员"
    )
    count = await db_session.scalar(select(func.count(User.id)))
    assert count == 1


@pytest.mark.parametrize(
    ("client_kwargs", "message"),
    [
        ({"error": httpx.ConnectError("connect failed")}, "微信登录服务暂时不可用，请稍后重试"),
        ({"invalid_json": True}, "微信登录失败，请重试"),
        ({"payload": {"errcode": 40029, "errmsg": "invalid code"}}, "微信登录失败，请重试"),
        ({"payload": {"session_key": "no-openid"}}, "微信登录失败，请重试"),
        ({"payload": ["unexpected"]}, "微信登录失败，请重试"),
    ],
)
async def test_wechat_login_external_failures(
    client, db_session, monkeypatch, client_kwargs, message
):
    monkeypatch.setattr(settings, "wechat_app_id", "wx-app-id")
    monkeypatch.setattr(settings, "wechat_app_secret", "wx-app-secret")
    patch_wechat_client(monkeypatch, **client_kwargs)

    response = await client.post("/api/v1/auth/wechat-login", json={"code": "bad-code"})
    assert_error_response(response, status_code=401, code=4010, message=message)
    assert "wx-app-secret" not in response.text
    assert "bad-code" not in response.text
    count = await db_session.scalar(select(func.count(User.id)))
    assert count == 0


@pytest.mark.parametrize(
    "payload",
    [{}, {"code": ""}, {"code": "x" * 257}],
)
async def test_wechat_login_request_validation_returns_422(
    client, db_session, monkeypatch, payload
):
    monkeypatch.setattr(settings, "wechat_app_id", "wx-app-id")
    monkeypatch.setattr(settings, "wechat_app_secret", "wx-app-secret")
    response = await client.post("/api/v1/auth/wechat-login", json=payload)
    assert response.status_code == 422
    assert response.json()["code"] == 4220


# ---- PATCH /users/me ----


async def test_update_me_nickname_and_avatar(client, db_session):
    user = await make_user(db_session, nickname="旧昵称", avatar_url="")

    response = await client.put(
        "/api/v1/users/me",
        json={"nickname": "  新昵称  "},
        headers=auth_header(user.id),
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["nickname"] == "新昵称"
    assert data["avatar_url"] == ""
    assert set(data.keys()) == {
        "id",
        "username",
        "nickname",
        "avatar_url",
        "total_xp",
        "quiz_count",
        "correct_count",
        "average_accuracy",
    }
    assert "openid" not in response.text
    assert "password_hash" not in response.text

    response = await client.put(
        "/api/v1/users/me",
        json={"avatar_url": "http://tmp/avatar.png"},
        headers=auth_header(user.id),
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["nickname"] == "新昵称"
    assert data["avatar_url"] == "http://tmp/avatar.png"

    me_response = await client.get("/api/v1/users/me", headers=auth_header(user.id))
    assert me_response.status_code == 200
    assert me_response.json()["data"]["nickname"] == "新昵称"
    assert me_response.json()["data"]["avatar_url"] == "http://tmp/avatar.png"


async def test_update_me_empty_payload_is_noop(client, db_session):
    user = await make_user(db_session, nickname="保持昵称", avatar_url="https://a/b.png")

    response = await client.put(
        "/api/v1/users/me", json={}, headers=auth_header(user.id)
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["nickname"] == "保持昵称"
    assert data["avatar_url"] == "https://a/b.png"


async def test_update_me_can_clear_avatar(client, db_session):
    user = await make_user(db_session, avatar_url="https://a/b.png")
    response = await client.put(
        "/api/v1/users/me",
        json={"avatar_url": ""},
        headers=auth_header(user.id),
    )
    assert response.status_code == 200
    assert response.json()["data"]["avatar_url"] == ""


@pytest.mark.parametrize(
    "payload",
    [
        {"nickname": ""},
        {"nickname": "   "},
        {"nickname": "x" * 101},
        {"avatar_url": "x" * 501},
    ],
)
async def test_update_me_validation_returns_422(client, db_session, payload):
    user = await make_user(db_session)
    response = await client.put(
        "/api/v1/users/me", json=payload, headers=auth_header(user.id)
    )
    assert response.status_code == 422
    assert response.json()["code"] == 4220
    await db_session.refresh(user)
    assert user.nickname == "已有用户"
    assert user.avatar_url == ""


async def test_update_me_requires_miniapp_token_and_isolates_users(
    client, db_session, monkeypatch
):
    user_a = await make_user(db_session, openid="openid-a", nickname="用户A")
    user_b = await make_user(db_session, openid="openid-b", nickname="用户B")

    response = await client.put("/api/v1/users/me", json={"nickname": "无token"})
    assert_error_response(response, status_code=401, code=4010)

    admin_token = create_admin_token(1)
    response = await client.put(
        "/api/v1/users/me",
        json={"nickname": "管理员改"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert_error_response(
        response, status_code=401, code=4010, message="无效的登录凭证"
    )

    response = await client.put(
        "/api/v1/users/me",
        json={"nickname": "只改A"},
        headers=auth_header(user_a.id),
    )
    assert response.status_code == 200
    await db_session.refresh(user_a)
    await db_session.refresh(user_b)
    assert user_a.nickname == "只改A"
    assert user_b.nickname == "用户B"


async def test_mock_login_and_wechat_login_coexist(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "mock_login_enabled", True)
    mock_user = await make_user(
        db_session,
        openid="mock-openid",
        username="student",
        nickname="测试学员",
    )
    mock_user.password_hash = hash_password("student123")
    await db_session.commit()
    monkeypatch.setattr(settings, "wechat_app_id", "wx-app-id")
    monkeypatch.setattr(settings, "wechat_app_secret", "wx-app-secret")
    patch_wechat_client(monkeypatch, payload={"openid": "wx-openid-coexist"})

    mock_response = await client.post(
        "/api/v1/auth/mock-login",
        json={"username": "student", "password": "student123"},
    )
    assert mock_response.status_code == 200
    assert mock_response.json()["data"]["user"]["id"] == mock_user.id

    # 微信登录按 openid 创建独立新用户，不影响 mock 内部账号
    wechat_response = await client.post(
        "/api/v1/auth/wechat-login", json={"code": "code-coexist"}
    )
    assert wechat_response.status_code == 200
    assert wechat_response.json()["data"]["user"]["id"] != mock_user.id
    count = await db_session.scalar(select(func.count(User.id)))
    assert count == 2

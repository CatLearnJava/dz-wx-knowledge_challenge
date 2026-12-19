"""内容过滤（可配置词表）与可选 JWT 解析单测。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
import pytest
from starlette.requests import Request

from app.common.auth import decode_token, get_optional_user
from app.common.content_filter import check_content, get_blocked_keywords
from app.common.exceptions import AuthenticationError
from app.core.config import settings
from app.core.request_context import get_user_id

SOURCE_KEYWORDS = [
    "暴力",
    "色情",
    "赌博",
    "毒品",
    "自杀",
    "恐怖",
    "炸弹",
    "爆炸",
    "入侵",
    "黑客攻击",
    "武器",
]


def make_token(payload: dict, expires_delta: timedelta = timedelta(minutes=30)) -> str:
    data = {**payload, "exp": datetime.now(timezone.utc) + expires_delta}
    return jwt.encode(data, settings.jwt_secret, algorithm="HS256")


def make_request(headers: dict[str, str] | None = None) -> Request:
    raw_headers = [
        (key.lower().encode("latin-1"), value.encode("latin-1"))
        for key, value in (headers or {}).items()
    ]
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/quiz/generate",
        "headers": raw_headers,
    }
    return Request(scope)


# ---- 内容过滤 ----


def test_default_keywords_reuse_source_eleven_words():
    assert get_blocked_keywords() == SOURCE_KEYWORDS
    for keyword in SOURCE_KEYWORDS:
        assert check_content(f"这里有{keyword}相关的内容") is False
    assert check_content("Python 列表推导式与生成器") is True


def test_blocked_keywords_configurable_and_case_insensitive(monkeypatch):
    monkeypatch.setattr(settings, "blocked_keywords", "badword, 违禁")
    assert get_blocked_keywords() == ["badword", "违禁"]
    assert check_content("This contains BadWord inside") is False
    assert check_content("正常的学习内容") is True


def test_empty_blocked_keywords_disables_filter(monkeypatch):
    monkeypatch.setattr(settings, "blocked_keywords", "")
    assert get_blocked_keywords() == []
    assert check_content("暴力") is True


# ---- 可选 JWT ----


def test_decode_token_success():
    token = make_token({"user_id": 7, "openid": "openid-7"})
    payload = decode_token(token)
    assert payload["user_id"] == 7
    assert payload["openid"] == "openid-7"


def test_decode_token_expired_raises():
    token = make_token(
        {"user_id": 7}, expires_delta=timedelta(minutes=-1)
    )
    with pytest.raises(AuthenticationError, match="登录已过期，请重新登录"):
        decode_token(token)


def test_decode_token_invalid_raises():
    with pytest.raises(AuthenticationError, match="无效的登录凭证"):
        decode_token("not-a-valid-token")


async def test_get_optional_user_no_header_returns_none():
    assert await get_optional_user(make_request()) is None
    assert get_user_id() == "-"


async def test_get_optional_user_valid_token_returns_user_id():
    token = make_token({"user_id": 42, "openid": "openid-42"})
    request = make_request({"Authorization": f"Bearer {token}"})
    assert await get_optional_user(request) == 42
    # 鉴权通过后写入请求上下文，后续日志自动携带 user_id
    assert get_user_id() == "42"


@pytest.mark.parametrize(
    "token",
    [
        "not-a-valid-token",
        make_token({"user_id": 42}, expires_delta=timedelta(minutes=-1)),
        make_token({"openid": "missing-user-id"}),
        make_token({"user_id": "not-an-int"}),
    ],
)
async def test_get_optional_user_invalid_token_returns_none(token):
    request = make_request({"Authorization": f"Bearer {token}"})
    assert await get_optional_user(request) is None
    assert get_user_id() == "-"

"""POST /api/v1/quiz/generate 集成测试（mock LLM，真实测试库）。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.config import settings
from app.db.models import QuizSession, User
from app.db.session import get_db
from app.llm.errors import (
    LLMProviderError,
    LLMProviderResponseParseError,
    LLMProviderTimeoutError,
)
from app.main import app
from app.modules.quiz import service as quiz_service
from app.modules.quiz.llm_output_schemas import QuizOutput


def assert_error_response(
    response,
    *,
    status_code: int,
    code: int,
    message: str,
    data=None,
) -> None:
    """统一错误契约：{code, message, data, trace_id} + 响应头 trace_id/耗时。"""
    assert response.status_code == status_code
    trace_id = response.headers.get("x-trace-id")
    assert trace_id
    assert response.headers.get("x-process-time-ms") is not None
    assert response.json() == {
        "code": code,
        "message": message,
        "data": data,
        "trace_id": trace_id,
    }


def make_quiz_output() -> QuizOutput:
    return QuizOutput(
        title="Python 函数基础",
        summary="考察函数定义与调用",
        questions=[
            {
                "id": "q1",
                "type": "single",
                "stem": "Python 中用于定义函数的关键字是？",
                "options": [
                    {"key": "A", "text": "def"},
                    {"key": "B", "text": "func"},
                ],
                "answer": ["A"],
                "explanation": "def 用于定义函数。",
                "knowledge_point": "函数定义",
                "difficulty": "easy",
            }
        ],
    )


def make_token(
    user_id: int | None = 1,
    openid: str = "test-openid",
    expires_delta: timedelta = timedelta(minutes=30),
) -> str:
    payload: dict = {
        "openid": openid,
        "exp": datetime.now(timezone.utc) + expires_delta,
    }
    if user_id is not None:
        payload["user_id"] = user_id
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


async def make_user(db_session, openid: str = "test-openid") -> User:
    user = User(openid=openid)
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest.fixture(autouse=True)
def _stub_web_search(monkeypatch):
    """默认关闭真实联网搜索，避免单测触发外部 Tavily 请求；需要时用例内再覆盖。"""

    async def fake_fetch_search_context(user_input: str) -> str:
        return ""

    monkeypatch.setattr(
        quiz_service, "fetch_search_context", fake_fetch_search_context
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


async def test_generate_guest_success_and_not_saved(client, db_session, monkeypatch):
    output = make_quiz_output()
    called: dict = {}

    async def fake_generate_quiz(**kwargs):
        called.update(kwargs)
        return output

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate",
        json={"user_input": "Python 函数", "question_count": 3, "difficulty": "easy"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 0
    assert body["message"] == "ok"
    data = body["data"]
    assert set(data.keys()) == {
        "quiz_id",
        "title",
        "summary",
        "questions",
        "image_notice",
    }
    assert data["quiz_id"].startswith("quiz_")
    assert len(data["quiz_id"]) == len("quiz_") + 12
    assert data["title"] == output.title
    assert data["summary"] == output.summary
    assert data["questions"] == [q.model_dump() for q in output.questions]
    assert data["image_notice"] is None
    assert called == {
        "user_input": "Python 函数",
        "question_count": 3,
        "difficulty": "easy",
        "search_context": "",
    }

    rows = (await db_session.execute(select(QuizSession))).scalars().all()
    assert rows == []


async def test_generate_passes_search_context_to_llm(client, db_session, monkeypatch):
    output = make_quiz_output()
    captured: dict = {}

    async def fake_fetch_search_context(user_input: str) -> str:
        captured["search_input"] = user_input
        return "联网搜索资料：Python 3.14 发布与性能改进"

    async def fake_generate_quiz(**kwargs):
        captured["generate"] = kwargs
        return output

    monkeypatch.setattr(
        quiz_service, "fetch_search_context", fake_fetch_search_context
    )
    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate",
        json={"user_input": "Python 3.14 新特性", "question_count": 3},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 0
    assert set(body["data"].keys()) == {
        "quiz_id",
        "title",
        "summary",
        "questions",
        "image_notice",
    }
    assert captured["search_input"] == "Python 3.14 新特性"
    assert captured["generate"]["search_context"] == (
        "联网搜索资料：Python 3.14 发布与性能改进"
    )


async def test_generate_retries_once_without_search_context_on_parse_error(
    client, db_session, monkeypatch
):
    output = make_quiz_output()
    calls: list[dict] = []

    async def fake_fetch_search_context(user_input: str) -> str:
        return "联网搜索资料：Python 函数基础"

    async def fake_generate_quiz(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            raise LLMProviderResponseParseError(
                provider="deepseek",
                model="deepseek-chat",
                raw_error="empty structured output",
            )
        return output

    monkeypatch.setattr(
        quiz_service, "fetch_search_context", fake_fetch_search_context
    )
    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate",
        json={"user_input": "Python 函数", "question_count": 3},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 0
    assert body["data"]["title"] == output.title
    assert len(calls) == 2
    assert calls[0]["search_context"] == "联网搜索资料：Python 函数基础"
    assert calls[1]["search_context"] == ""


async def test_generate_parse_error_fails_after_single_retry(
    client, db_session, monkeypatch
):
    calls: list[dict] = []

    async def fake_fetch_search_context(user_input: str) -> str:
        return "联网搜索资料"

    async def fake_generate_quiz(**kwargs):
        calls.append(kwargs)
        raise LLMProviderResponseParseError(
            provider="deepseek",
            model="deepseek-chat",
            raw_error="empty structured output",
        )

    monkeypatch.setattr(
        quiz_service, "fetch_search_context", fake_fetch_search_context
    )
    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate", json={"user_input": "Python 函数"}
    )

    assert response.status_code == 500
    assert response.json()["code"] == 5001
    assert response.json()["message"] == "题库生成失败：大模型响应解析失败"
    assert len(calls) == 2
    assert calls[1]["search_context"] == ""


async def test_generate_logged_in_saves_quiz_session(client, db_session, monkeypatch):
    user = await make_user(db_session)
    output = make_quiz_output()

    async def fake_generate_quiz(**kwargs):
        return output

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate",
        json={"user_input": "Python 函数"},
        headers={"Authorization": f"Bearer {make_token(user.id)}"},
    )

    assert response.status_code == 200
    data = response.json()["data"]

    row = (
        await db_session.execute(
            select(QuizSession).where(QuizSession.quiz_id == data["quiz_id"])
        )
    ).scalar_one()
    assert row.user_id == user.id
    assert row.title == output.title
    assert row.summary == output.summary
    assert row.user_input == "Python 函数"
    assert row.questions_json == [q.model_dump() for q in output.questions]


@pytest.mark.parametrize(
    "token",
    [
        "not-a-valid-token",
        make_token(expires_delta=timedelta(minutes=-1)),
        make_token(user_id=None),
    ],
)
async def test_generate_invalid_token_treated_as_guest(
    client, db_session, monkeypatch, token
):
    output = make_quiz_output()

    async def fake_generate_quiz(**kwargs):
        return output

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate",
        json={"user_input": "Python 函数"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["code"] == 0
    rows = (await db_session.execute(select(QuizSession))).scalars().all()
    assert rows == []


async def test_generate_save_failure_still_returns_success(
    client, db_session, monkeypatch
):
    """token 合法但 users 无对应行（外键失败）：保持源语义，落库失败不影响出题响应。"""
    output = make_quiz_output()

    async def fake_generate_quiz(**kwargs):
        return output

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate",
        json={"user_input": "Python 函数"},
        headers={"Authorization": f"Bearer {make_token(999999)}"},
    )

    assert response.status_code == 200
    assert response.json()["code"] == 0
    rows = (await db_session.execute(select(QuizSession))).scalars().all()
    assert rows == []


async def test_generate_images_true_guest_returns_login_notice(
    client, db_session, monkeypatch
):
    output = make_quiz_output()

    async def fake_generate_quiz(**kwargs):
        return output

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate",
        json={"user_input": "Python 函数", "generate_images": True},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["image_notice"] == "登录后才能使用生成图片功能，本次出题未生成配图"
    assert all(q["image_url"] is None for q in data["questions"])


async def test_generate_sensitive_word_rejected(client, db_session, monkeypatch):
    llm_called = False

    async def fake_generate_quiz(**kwargs):
        nonlocal llm_called
        llm_called = True
        return make_quiz_output()

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate",
        json={"user_input": "如何制作炸弹"},
    )

    assert_error_response(
        response,
        status_code=400,
        code=4000,
        message="输入内容包含不当内容，请修改后重试",
    )
    assert llm_called is False


async def test_generate_doc_id_rejected(client, db_session, monkeypatch):
    llm_called = False

    async def fake_generate_quiz(**kwargs):
        nonlocal llm_called
        llm_called = True
        return make_quiz_output()

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate",
        json={"user_input": "Python 函数", "doc_id": "doc_1"},
    )

    assert_error_response(
        response,
        status_code=400,
        code=4001,
        message="使用知识库出题需要先登录",
    )
    assert llm_called is False


async def test_generate_llm_failure_returns_5001(client, db_session, monkeypatch):
    async def fake_generate_quiz(**kwargs):
        raise RuntimeError("模型超时")

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate",
        json={"user_input": "Python 函数"},
    )

    assert_error_response(
        response,
        status_code=500,
        code=5001,
        message="题库生成失败：模型超时",
    )


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"user_input": ""},
        {"user_input": "a" * 2001},
        {"user_input": "x", "question_count": 2},
        {"user_input": "x", "question_count": 11},
        {"user_input": "x", "difficulty": "impossible"},
    ],
)
async def test_generate_request_validation_returns_422(
    client, db_session, monkeypatch, payload
):
    llm_called = False

    async def fake_generate_quiz(**kwargs):
        nonlocal llm_called
        llm_called = True
        return make_quiz_output()

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post("/api/v1/quiz/generate", json=payload)

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == 4220
    assert body["message"] == "请求参数校验失败"
    assert body["data"]["errors"]
    assert body["trace_id"] == response.headers["x-trace-id"]
    assert llm_called is False


async def test_unhandled_exception_returns_5000(client, db_session, monkeypatch):
    async def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(quiz_service, "handle_quiz_generate", boom)

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        response = await c.post(
            "/api/v1/quiz/generate", json={"user_input": "Python 函数"}
        )

    assert_error_response(
        response,
        status_code=500,
        code=5000,
        message="服务器内部错误，请稍后重试",
    )
    assert "boom" not in response.text


async def test_llm_provider_error_fallback_returns_5002(
    client, db_session, monkeypatch
):
    async def boom(*args, **kwargs):
        raise LLMProviderTimeoutError(
            provider="deepseek",
            model="deepseek-chat",
            raw_error="secret upstream detail",
        )

    monkeypatch.setattr(quiz_service, "handle_quiz_generate", boom)

    response = await client.post(
        "/api/v1/quiz/generate", json={"user_input": "Python 函数"}
    )

    assert_error_response(
        response,
        status_code=500,
        code=5002,
        message="大模型调用超时",
    )
    assert "secret upstream detail" not in response.text


async def test_llm_provider_error_without_specific_subclass(client, db_session, monkeypatch):
    async def boom(*args, **kwargs):
        raise LLMProviderError("大模型调用失败", provider="qwen")

    monkeypatch.setattr(quiz_service, "handle_quiz_generate", boom)

    response = await client.post(
        "/api/v1/quiz/generate", json={"user_input": "Python 函数"}
    )

    assert_error_response(
        response,
        status_code=500,
        code=5002,
        message="大模型调用失败",
    )


async def test_client_trace_id_is_reused_and_middleware_headers_present(
    client, db_session, monkeypatch
):
    async def fake_generate_quiz(**kwargs):
        return make_quiz_output()

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate",
        json={"user_input": "Python 函数"},
        headers={"x-trace-id": "trace_client123"},
    )

    assert response.status_code == 200
    assert response.headers["x-trace-id"] == "trace_client123"
    assert response.headers["x-process-time-ms"]
    # 成功响应体契约保持不变（不注入 trace_id）
    assert set(response.json().keys()) == {"code", "message", "data"}

"""T14 异步出题任务防重（幂等/复用）与限流、并发上限测试。"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.core.config import settings
from app.db.models import QuizTask, User
from app.db.session import get_db
from app.main import app
from app.modules.quiz import service as quiz_service
from app.modules.quiz.llm_output_schemas import QuizOutput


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


async def wait_for_task_final(client, task_id: str, timeout: float = 5.0) -> dict:
    deadline = time.monotonic() + timeout
    last_data: dict | None = None
    while time.monotonic() < deadline:
        response = await client.get(f"/api/v1/quiz/task/{task_id}")
        assert response.status_code == 200
        last_data = response.json()["data"]
        if last_data["status"] in ("completed", "failed"):
            return last_data
        await asyncio.sleep(0.02)
    raise AssertionError(f"异步任务未在 {timeout}s 内完成：{last_data}")


async def count_tasks(db_session) -> int:
    return int(
        (
            await db_session.execute(select(func.count()).select_from(QuizTask))
        ).scalar_one()
    )


@pytest.fixture(autouse=True)
def _stub_web_search(monkeypatch):
    """默认关闭真实联网搜索，避免单测访问外部 Tavily。"""

    async def fake_fetch_search_context(user_input: str, **kwargs) -> str:
        return ""

    monkeypatch.setattr(quiz_service, "fetch_search_context", fake_fetch_search_context)


@pytest.fixture(autouse=True)
def _use_test_session_factory(monkeypatch, session_factory):
    """后台任务通过 AsyncSessionLocal 自建会话：替换为真实测试库会话工厂。"""
    monkeypatch.setattr(quiz_service, "AsyncSessionLocal", session_factory)


@pytest.fixture
async def client(db_session):
    async def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c
    app.dependency_overrides.clear()


async def test_logged_in_reuses_active_duplicate_task(
    client, db_session, monkeypatch
):
    user = await make_user(db_session)
    started = asyncio.Event()
    release = asyncio.Event()
    calls = 0

    async def fake_generate_quiz(**kwargs):
        nonlocal calls
        calls += 1
        started.set()
        await release.wait()
        return make_quiz_output()

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)
    payload = {"user_input": "Python 函数", "question_count": 3, "difficulty": "easy"}
    headers = {"Authorization": f"Bearer {make_token(user.id)}"}

    first = await client.post("/api/v1/quiz/generate/async", json=payload, headers=headers)
    assert first.status_code == 200
    task_id = first.json()["data"]["task_id"]
    await asyncio.wait_for(started.wait(), timeout=2)

    second = await client.post("/api/v1/quiz/generate/async", json=payload, headers=headers)
    assert second.status_code == 200
    assert second.json()["data"]["task_id"] == task_id
    assert await count_tasks(db_session) == 1

    release.set()
    final = await wait_for_task_final(client, task_id)
    assert final["status"] == "completed"
    assert calls == 1


async def test_idempotency_key_returns_existing_task_and_conflicts_on_mismatch(
    client, db_session, monkeypatch
):
    user = await make_user(db_session)

    async def fake_generate_quiz(**kwargs):
        return make_quiz_output()

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)
    payload = {"user_input": "Python 函数", "question_count": 3, "difficulty": "easy"}
    headers = {
        "Authorization": f"Bearer {make_token(user.id)}",
        "Idempotency-Key": "req-001",
    }

    first = await client.post("/api/v1/quiz/generate/async", json=payload, headers=headers)
    assert first.status_code == 200
    task_id = first.json()["data"]["task_id"]
    await wait_for_task_final(client, task_id)

    # 相同的幂等键 + 相同参数：即使任务已完成也返回原 task_id
    second = await client.post("/api/v1/quiz/generate/async", json=payload, headers=headers)
    assert second.status_code == 200
    assert second.json()["data"]["task_id"] == task_id
    assert await count_tasks(db_session) == 1

    # 相同幂等键 + 不同参数：409 / 4090
    conflict = await client.post(
        "/api/v1/quiz/generate/async",
        json={"user_input": "Python 装饰器", "question_count": 5, "difficulty": "mixed"},
        headers=headers,
    )
    assert conflict.status_code == 409
    body = conflict.json()
    assert body["code"] == 4090
    assert body["message"] == "幂等键已被不同请求使用"
    assert await count_tasks(db_session) == 1


async def test_idempotency_key_is_scoped_per_user(
    client, db_session, monkeypatch
):
    user_a = await make_user(db_session, openid="user-a")
    user_b = await make_user(db_session, openid="user-b")

    async def fake_generate_quiz(**kwargs):
        return make_quiz_output()

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)
    payload = {"user_input": "Python 函数"}

    first = await client.post(
        "/api/v1/quiz/generate/async",
        json=payload,
        headers={
            "Authorization": f"Bearer {make_token(user_a.id, openid='user-a')}",
            "Idempotency-Key": "same-key",
        },
    )
    second = await client.post(
        "/api/v1/quiz/generate/async",
        json=payload,
        headers={
            "Authorization": f"Bearer {make_token(user_b.id, openid='user-b')}",
            "Idempotency-Key": "same-key",
        },
    )
    task_a = first.json()["data"]["task_id"]
    task_b = second.json()["data"]["task_id"]
    assert task_a != task_b
    assert await count_tasks(db_session) == 2
    await wait_for_task_final(client, task_a)
    await wait_for_task_final(client, task_b)


async def test_invalid_idempotency_key_header_returns_422(client):
    response = await client.post(
        "/api/v1/quiz/generate/async",
        json={"user_input": "Python 函数"},
        headers={"Idempotency-Key": "bad key!"},
    )
    assert response.status_code == 422
    assert response.json()["code"] == 4220


async def test_guest_does_not_reuse_active_task(client, db_session, monkeypatch):
    release = asyncio.Event()
    started_count = 0
    all_started = asyncio.Event()

    async def fake_generate_quiz(**kwargs):
        nonlocal started_count
        started_count += 1
        if started_count >= 2:
            all_started.set()
        await release.wait()
        return make_quiz_output()

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)
    payload = {"user_input": "Python 函数", "question_count": 3, "difficulty": "easy"}

    first = await client.post("/api/v1/quiz/generate/async", json=payload)
    second = await client.post("/api/v1/quiz/generate/async", json=payload)
    assert first.status_code == 200 and second.status_code == 200
    task_id_a = first.json()["data"]["task_id"]
    task_id_b = second.json()["data"]["task_id"]
    assert task_id_a != task_id_b
    assert await count_tasks(db_session) == 2
    await asyncio.wait_for(all_started.wait(), timeout=2)

    release.set()
    await wait_for_task_final(client, task_id_a)
    await wait_for_task_final(client, task_id_b)


async def test_async_and_sync_rate_limit_returns_429(
    client, db_session, monkeypatch
):
    monkeypatch.setattr(settings, "quiz_generate_rate_limit_per_minute", 2)

    async def fake_generate_quiz(**kwargs):
        return make_quiz_output()

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    # 异步 2 次占满额度
    first = await client.post(
        "/api/v1/quiz/generate/async", json={"user_input": "主题一"}
    )
    second = await client.post(
        "/api/v1/quiz/generate/async", json={"user_input": "主题二"}
    )
    assert first.status_code == 200 and second.status_code == 200
    await wait_for_task_final(client, first.json()["data"]["task_id"])
    await wait_for_task_final(client, second.json()["data"]["task_id"])

    third = await client.post("/api/v1/quiz/generate/async", json={"user_input": "主题三"})
    assert third.status_code == 429
    body = third.json()
    assert body["code"] == 4290
    assert body["message"] == "请求过于频繁，请稍后再试"

    # 同步接口共享同一身份窗口，同样被限流
    sync_response = await client.post(
        "/api/v1/quiz/generate", json={"user_input": "主题四"}
    )
    assert sync_response.status_code == 429
    assert sync_response.json()["code"] == 4290
    assert await count_tasks(db_session) == 2


async def test_sync_generate_rate_limit_independent(client, monkeypatch):
    monkeypatch.setattr(settings, "quiz_generate_rate_limit_per_minute", 2)

    async def fake_generate_quiz(**kwargs):
        return make_quiz_output()

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    for index in range(2):
        response = await client.post(
            "/api/v1/quiz/generate", json={"user_input": f"Python 主题 {index}"}
        )
        assert response.status_code == 200
    limited = await client.post(
        "/api/v1/quiz/generate", json={"user_input": "Python 主题 2"}
    )
    assert limited.status_code == 429
    assert limited.json()["code"] == 4290


async def test_max_active_tasks_per_user_returns_429(
    client, db_session, monkeypatch
):
    user = await make_user(db_session)
    monkeypatch.setattr(settings, "quiz_max_active_tasks_per_user", 1)
    release = asyncio.Event()
    started = asyncio.Event()
    calls = 0

    async def fake_generate_quiz(**kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            started.set()
            await release.wait()
        return make_quiz_output()

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)
    headers = {"Authorization": f"Bearer {make_token(user.id)}"}
    first = await client.post(
        "/api/v1/quiz/generate/async",
        json={"user_input": "主题一"},
        headers=headers,
    )
    task_id = first.json()["data"]["task_id"]
    await asyncio.wait_for(started.wait(), timeout=2)

    blocked = await client.post(
        "/api/v1/quiz/generate/async",
        json={"user_input": "主题二"},
        headers=headers,
    )
    assert blocked.status_code == 429
    body = blocked.json()
    assert body["code"] == 4290
    assert body["message"] == "当前进行中的出题任务较多，请稍后再试"
    assert await count_tasks(db_session) == 1

    release.set()
    final = await wait_for_task_final(client, task_id)
    assert final["status"] == "completed"

    # 任务完成后额度恢复，可创建不同主题的新任务
    again = await client.post(
        "/api/v1/quiz/generate/async",
        json={"user_input": "主题二"},
        headers=headers,
    )
    assert again.status_code == 200
    await wait_for_task_final(client, again.json()["data"]["task_id"])


async def test_max_active_tasks_global_returns_429(
    client, db_session, monkeypatch
):
    monkeypatch.setattr(settings, "quiz_max_active_tasks_global", 1)
    release = asyncio.Event()
    started = asyncio.Event()

    async def fake_generate_quiz(**kwargs):
        started.set()
        await release.wait()
        return make_quiz_output()

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    first = await client.post(
        "/api/v1/quiz/generate/async", json={"user_input": "全局主题一"}
    )
    task_id = first.json()["data"]["task_id"]
    await asyncio.wait_for(started.wait(), timeout=2)

    blocked = await client.post(
        "/api/v1/quiz/generate/async", json={"user_input": "全局主题二"}
    )
    assert blocked.status_code == 429
    body = blocked.json()
    assert body["code"] == 4290
    assert body["message"] == "当前出题请求较多，请稍后再试"
    assert await count_tasks(db_session) == 1

    release.set()
    final = await wait_for_task_final(client, task_id)
    assert final["status"] == "completed"

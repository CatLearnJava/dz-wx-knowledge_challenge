"""T13 异步出题任务接口集成测试（真实测试库 + mock LLM/搜索）。"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.config import settings
from app.db.models import QuizSession, QuizTask, User
from app.db.session import get_db
from app.llm.errors import LLMProviderResponseParseError, LLMProviderTimeoutError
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
    """轮询直到任务进入 completed/failed；超时失败便于定位。"""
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


@pytest.fixture(autouse=True)
def _stub_web_search(monkeypatch):
    """默认关闭真实联网搜索，避免单测访问外部 Tavily。"""

    async def fake_fetch_search_context(user_input: str, **kwargs) -> str:
        return ""

    monkeypatch.setattr(
        quiz_service, "fetch_search_context", fake_fetch_search_context
    )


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


async def test_create_task_guest_immediate_return_and_complete(
    client, db_session, monkeypatch
):
    output = make_quiz_output()
    started = asyncio.Event()
    release = asyncio.Event()
    captured: dict = {}

    async def fake_fetch_search_context(user_input: str, **kwargs) -> str:
        captured["search_input"] = user_input
        return "联网搜索资料：Python 函数基础"

    async def fake_generate_quiz(**kwargs):
        captured["generate_kwargs"] = kwargs
        started.set()
        await release.wait()
        return output

    monkeypatch.setattr(
        quiz_service, "fetch_search_context", fake_fetch_search_context
    )
    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate/async",
        json={"user_input": "Python 函数", "question_count": 3, "difficulty": "easy"},
    )

    # 立即返回 task_id，不等待后台出题完成
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 0
    task_id = body["data"]["task_id"]
    assert task_id.startswith("task_")
    assert len(task_id) == len("task_") + 12
    assert not release.is_set()

    await asyncio.wait_for(started.wait(), timeout=2)
    # 后台已把任务推进到 running（生成被 release 阻塞中）
    running = await client.get(f"/api/v1/quiz/task/{task_id}")
    assert running.json()["data"]["status"] == "running"
    assert running.json()["data"]["result"] is None
    assert running.json()["data"]["progress_message"] == "AI 正在生成题目"

    release.set()
    final = await wait_for_task_final(client, task_id)

    assert final["task_id"] == task_id
    assert final["status"] == "completed"
    assert final["error_message"] is None
    assert final["progress_message"] is None
    result = final["result"]
    assert set(result.keys()) == {
        "quiz_id",
        "title",
        "summary",
        "questions",
        "image_notice",
    }
    assert result["quiz_id"].startswith("quiz_")
    assert result["title"] == output.title
    assert result["summary"] == output.summary
    assert result["questions"] == [q.model_dump() for q in output.questions]
    assert result["image_notice"] is None

    assert captured["search_input"] == "Python 函数"
    assert captured["generate_kwargs"]["search_context"] == "联网搜索资料：Python 函数基础"
    assert captured["generate_kwargs"]["question_count"] == 3
    assert captured["generate_kwargs"]["difficulty"] == "easy"

    # 游客不落库 quiz_sessions
    rows = (await db_session.execute(select(QuizSession))).scalars().all()
    assert rows == []


async def test_create_task_logged_in_saves_quiz_session_and_result_consistent(
    client, db_session, monkeypatch
):
    user = await make_user(db_session)
    output = make_quiz_output()

    async def fake_generate_quiz(**kwargs):
        return output

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate/async",
        json={"user_input": "Python 函数"},
        headers={"Authorization": f"Bearer {make_token(user.id)}"},
    )
    task_id = response.json()["data"]["task_id"]
    final = await wait_for_task_final(client, task_id)
    assert final["status"] == "completed"
    quiz_id = final["result"]["quiz_id"]

    row = (
        await db_session.execute(
            select(QuizSession).where(QuizSession.quiz_id == quiz_id)
        )
    ).scalar_one()
    assert row.user_id == user.id
    assert row.title == output.title
    assert row.summary == output.summary
    assert row.user_input == "Python 函数"
    assert row.questions_json == [q.model_dump() for q in output.questions]


async def test_create_task_invalid_token_treated_as_guest(client, db_session, monkeypatch):
    output = make_quiz_output()

    async def fake_generate_quiz(**kwargs):
        return output

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate/async",
        json={"user_input": "Python 函数"},
        headers={"Authorization": "Bearer not-a-valid-token"},
    )
    assert response.status_code == 200
    task_id = response.json()["data"]["task_id"]

    final = await wait_for_task_final(client, task_id)
    assert final["status"] == "completed"
    rows = (await db_session.execute(select(QuizSession))).scalars().all()
    assert rows == []


async def test_create_task_save_failure_still_completed(client, db_session, monkeypatch):
    """token 合法但 users 无对应行（外键失败）：落库失败不影响任务完成。"""
    output = make_quiz_output()

    async def fake_generate_quiz(**kwargs):
        return output

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate/async",
        json={"user_input": "Python 函数"},
        headers={"Authorization": f"Bearer {make_token(999999)}"},
    )
    task_id = response.json()["data"]["task_id"]
    final = await wait_for_task_final(client, task_id)

    assert final["status"] == "completed"
    assert final["result"]["quiz_id"].startswith("quiz_")
    rows = (await db_session.execute(select(QuizSession))).scalars().all()
    assert rows == []


async def test_create_task_sensitive_word_rejected_without_task_row(
    client, db_session, monkeypatch
):
    llm_called = False

    async def fake_generate_quiz(**kwargs):
        nonlocal llm_called
        llm_called = True
        return make_quiz_output()

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate/async",
        json={"user_input": "如何制作炸弹"},
    )

    assert response.status_code == 400
    assert response.json()["code"] == 4000
    assert response.json()["message"] == "输入内容包含不当内容，请修改后重试"
    assert llm_called is False
    rows = (await db_session.execute(select(QuizTask))).scalars().all()
    assert rows == []


async def test_create_task_doc_id_rejected_without_task_row(
    client, db_session, monkeypatch
):
    llm_called = False

    async def fake_generate_quiz(**kwargs):
        nonlocal llm_called
        llm_called = True
        return make_quiz_output()

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate/async",
        json={"user_input": "Python 函数", "doc_id": "doc_1"},
    )

    assert response.status_code == 400
    assert response.json()["code"] == 4001
    assert response.json()["message"] == "知识库出题功能暂未开放，请稍后重试"
    assert llm_called is False
    rows = (await db_session.execute(select(QuizTask))).scalars().all()
    assert rows == []


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"user_input": ""},
        {"user_input": "a" * 2001},
        {"user_input": "x", "question_count": 2},
        {"user_input": "x", "difficulty": "impossible"},
    ],
)
async def test_create_task_validation_returns_422(
    client, db_session, monkeypatch, payload
):
    llm_called = False

    async def fake_generate_quiz(**kwargs):
        nonlocal llm_called
        llm_called = True
        return make_quiz_output()

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post("/api/v1/quiz/generate/async", json=payload)

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == 4220
    assert body["message"] == "请求参数校验失败"
    assert llm_called is False
    rows = (await db_session.execute(select(QuizTask))).scalars().all()
    assert rows == []


async def test_task_llm_failure_marks_failed_with_safe_message(
    client, db_session, monkeypatch
):
    async def fake_generate_quiz(**kwargs):
        raise LLMProviderTimeoutError(
            provider="deepseek",
            model="deepseek-chat",
            raw_error="secret upstream detail",
        )

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate/async", json={"user_input": "Python 函数"}
    )
    task_id = response.json()["data"]["task_id"]
    final = await wait_for_task_final(client, task_id)

    assert final["status"] == "failed"
    assert final["result"] is None
    assert final["error_message"] == "题库生成失败：大模型调用超时"
    assert "secret upstream detail" not in str(final)
    rows = (await db_session.execute(select(QuizSession))).scalars().all()
    assert rows == []


async def test_task_generic_failure_marks_failed_without_leaking_details(
    client, db_session, monkeypatch
):
    async def fake_generate_quiz(**kwargs):
        raise RuntimeError("secret stack boom")

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate/async", json={"user_input": "Python 函数"}
    )
    task_id = response.json()["data"]["task_id"]
    final = await wait_for_task_final(client, task_id)

    assert final["status"] == "failed"
    assert final["result"] is None
    assert final["error_message"] == "题库生成失败，请稍后重试"
    assert "secret stack boom" not in str(final)


async def test_task_timeout_marks_failed(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "quiz_task_timeout_seconds", 0.05)

    async def slow_generate_quiz(**kwargs):
        await asyncio.sleep(1)
        return make_quiz_output()

    monkeypatch.setattr(quiz_service, "generate_quiz", slow_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate/async", json={"user_input": "Python 函数"}
    )
    task_id = response.json()["data"]["task_id"]
    final = await wait_for_task_final(client, task_id)

    assert final["status"] == "failed"
    assert final["result"] is None
    assert final["error_message"] == "出题任务超时，请稍后重试"


async def test_task_reports_search_degraded_progress_message(
    client, db_session, monkeypatch
):
    output = make_quiz_output()
    started = asyncio.Event()
    release = asyncio.Event()
    captured: dict = {}

    async def fake_fetch_search_context(user_input: str, *, on_degraded=None) -> str:
        if on_degraded is not None:
            on_degraded("联网搜索失败，已降级为直接出题")
        return ""

    async def fake_generate_quiz(**kwargs):
        captured["generate_kwargs"] = kwargs
        started.set()
        await release.wait()
        return output

    monkeypatch.setattr(
        quiz_service, "fetch_search_context", fake_fetch_search_context
    )
    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate/async", json={"user_input": "Python 函数"}
    )
    task_id = response.json()["data"]["task_id"]
    await asyncio.wait_for(started.wait(), timeout=2)

    running = await client.get(f"/api/v1/quiz/task/{task_id}")
    data = running.json()["data"]
    assert data["status"] == "running"
    assert data["progress_message"] == "联网搜索失败，已降级为直接出题"

    release.set()
    final = await wait_for_task_final(client, task_id)
    assert final["status"] == "completed"
    assert final["progress_message"] is None
    assert captured["generate_kwargs"]["search_context"] == ""
    assert task_id not in quiz_service._task_progress


async def test_task_llm_parse_failure_retries_once_without_search_context(
    client, db_session, monkeypatch
):
    output = make_quiz_output()
    calls: list[dict] = []
    retry_started = asyncio.Event()
    release_retry = asyncio.Event()

    async def fake_fetch_search_context(user_input: str, **kwargs) -> str:
        return "联网搜索资料：Python 函数基础"

    async def fake_generate_quiz(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            raise LLMProviderResponseParseError(
                provider="deepseek",
                model="deepseek-chat",
                raw_error="empty structured output",
            )
        retry_started.set()
        await release_retry.wait()
        return output

    monkeypatch.setattr(
        quiz_service, "fetch_search_context", fake_fetch_search_context
    )
    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate/async", json={"user_input": "Python 函数"}
    )
    task_id = response.json()["data"]["task_id"]
    await asyncio.wait_for(retry_started.wait(), timeout=2)

    running = await client.get(f"/api/v1/quiz/task/{task_id}")
    assert running.json()["data"]["progress_message"] == "模型出题响应异常，正在重试"

    release_retry.set()
    final = await wait_for_task_final(client, task_id)
    assert final["status"] == "completed"
    assert len(calls) == 2
    assert calls[0]["search_context"] == "联网搜索资料：Python 函数基础"
    assert calls[1]["search_context"] == ""
    assert task_id not in quiz_service._task_progress


async def test_task_llm_parse_failure_retries_only_once_then_failed(
    client, db_session, monkeypatch
):
    calls: list[dict] = []

    async def fake_fetch_search_context(user_input: str, **kwargs) -> str:
        return "联网搜索资料：Python 函数基础"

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
        "/api/v1/quiz/generate/async", json={"user_input": "Python 函数"}
    )
    task_id = response.json()["data"]["task_id"]
    final = await wait_for_task_final(client, task_id)

    assert final["status"] == "failed"
    assert final["result"] is None
    assert final["error_message"] == "题库生成失败：大模型响应解析失败"
    assert final["progress_message"] is None
    assert len(calls) == 2
    assert calls[0]["search_context"] == "联网搜索资料：Python 函数基础"
    assert calls[1]["search_context"] == ""
    assert task_id not in quiz_service._task_progress


async def test_task_status_pending_shape_and_not_found(client, db_session):
    pending = QuizTask(
        task_id="task_pending00001",
        user_id=None,
        status="pending",
        user_input="Python 函数",
        question_count=5,
        difficulty="mixed",
    )
    db_session.add(pending)
    await db_session.commit()

    response = await client.get("/api/v1/quiz/task/task_pending00001")
    assert response.status_code == 200
    assert response.json()["data"] == {
        "task_id": "task_pending00001",
        "status": "pending",
        "result": None,
        "error_message": None,
        "progress_message": None,
    }

    missing = await client.get("/api/v1/quiz/task/task_missing00001")
    assert missing.status_code == 500
    assert missing.json()["code"] == 5001
    assert missing.json()["message"] == "任务不存在"


async def test_recover_stale_tasks_marks_pending_and_running_failed(
    db_session, session_factory, monkeypatch
):
    monkeypatch.setattr(quiz_service, "AsyncSessionLocal", session_factory)

    result_payload = {
        "quiz_id": "quiz_done00000001",
        "title": "已完成",
        "summary": "摘要",
        "questions": [],
        "image_notice": None,
    }
    db_session.add_all(
        [
            QuizTask(
                task_id="task_stale_pending1",
                user_id=None,
                status="pending",
                user_input="a",
                question_count=3,
                difficulty="easy",
            ),
            QuizTask(
                task_id="task_stale_running1",
                user_id=None,
                status="running",
                user_input="b",
                question_count=3,
                difficulty="easy",
            ),
            QuizTask(
                task_id="task_done00000001",
                user_id=None,
                status="completed",
                user_input="c",
                question_count=3,
                difficulty="easy",
                result_json=result_payload,
            ),
            QuizTask(
                task_id="task_failed000001",
                user_id=None,
                status="failed",
                user_input="d",
                question_count=3,
                difficulty="easy",
                error_message="原始失败原因",
            ),
        ]
    )
    await db_session.commit()

    recovered = await quiz_service.recover_stale_quiz_tasks()

    assert recovered == 2
    rows = {
        row.task_id: row
        for row in (await db_session.execute(select(QuizTask))).scalars().all()
    }
    for task_id in ("task_stale_pending1", "task_stale_running1"):
        assert rows[task_id].status == "failed"
        assert rows[task_id].error_message == "服务重启导致任务中断，请重试"

    assert rows["task_done00000001"].status == "completed"
    assert rows["task_done00000001"].result_json == result_payload
    assert rows["task_failed000001"].status == "failed"
    assert rows["task_failed000001"].error_message == "原始失败原因"

    # 幂等：再次执行无遗留任务可回收
    assert await quiz_service.recover_stale_quiz_tasks() == 0

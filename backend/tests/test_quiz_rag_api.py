"""知识库出题（doc_id RAG）集成测试（真实测试库 + mock 检索/LLM/联网搜索）。"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.common.exceptions import KnowledgeBaseError
from app.core.config import settings
from app.db.models import KbDocument, QuizSession, QuizTask, User
from app.db.session import get_db
from app.llm.errors import LLMProviderResponseParseError
from app.main import app
from app.modules.knowledge import repository as knowledge_repository
from app.modules.quiz import service as quiz_service
from app.modules.quiz.llm_output_schemas import QuizOutput


def make_quiz_output() -> QuizOutput:
    return QuizOutput(
        title="Python 基础",
        summary="考察 Python 基础",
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


def make_token(user_id: int, openid: str = "rag-openid") -> str:
    return jwt.encode(
        {
            "openid": openid,
            "user_id": user_id,
            "aud": "miniapp",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=30),
        },
        settings.jwt_secret,
        algorithm="HS256",
    )


async def make_user(db_session, openid: str = "rag-openid") -> User:
    user = User(openid=openid)
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


async def make_ready_doc(
    db_session,
    *,
    user_id: int,
    doc_id: str = "doc_ready",
    status: str = "ready",
    expires_at: datetime | None = None,
) -> KbDocument:
    doc = await knowledge_repository.create_document(
        db_session,
        doc_id=doc_id,
        user_id=user_id,
        file_name="python笔记.md",
        file_type="md",
        file_size=100,
        file_path=f"{user_id}/{doc_id}.md",
        expires_at=expires_at
        or (datetime.now(timezone.utc) + timedelta(days=7)),
    )
    await knowledge_repository.update_document_status(
        db_session,
        doc_id,
        status=status,
        chunk_count=2 if status == "ready" else 0,
    )
    return doc


@pytest.fixture(autouse=True)
def _stub_web_search(monkeypatch):
    async def fake_fetch_search_context(user_input: str, **kwargs) -> str:
        return ""

    monkeypatch.setattr(
        quiz_service, "fetch_search_context", fake_fetch_search_context
    )


@pytest.fixture(autouse=True)
def _use_test_session_factory(monkeypatch, session_factory):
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


async def wait_for_task_final(client, task_id: str, timeout: float = 5.0) -> dict:
    deadline = time.monotonic() + timeout
    last: dict | None = None
    while time.monotonic() < deadline:
        response = await client.get(f"/api/v1/quiz/task/{task_id}")
        assert response.status_code == 200
        last = response.json()["data"]
        if last["status"] in ("completed", "failed"):
            return last
        await asyncio.sleep(0.02)
    raise AssertionError(f"异步任务未在 {timeout}s 内完成：{last}")


async def test_sync_generate_with_doc_id_uses_rag_only_by_default(
    client, db_session, monkeypatch
):
    user = await make_user(db_session)
    await make_ready_doc(db_session, user_id=user.id)
    token = make_token(user.id)
    output = make_quiz_output()
    captured: dict = {"rag_calls": 0, "search_calls": 0}

    async def fake_rag_context(**kwargs) -> str:
        captured["rag_calls"] += 1
        captured["rag_kwargs"] = kwargs
        return "【资料1｜来源：python笔记.md · 函数】\ndef 用于定义函数。"

    async def fake_search_context(*args, **kwargs) -> str:
        captured["search_calls"] += 1
        return "联网资料"

    async def fake_generate_quiz(**kwargs):
        captured["generate_kwargs"] = kwargs
        return output

    monkeypatch.setattr(quiz_service, "fetch_rag_context", fake_rag_context)
    monkeypatch.setattr(quiz_service, "fetch_search_context", fake_search_context)
    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate",
        json={"user_input": "函数怎么定义", "doc_id": "doc_ready"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    assert response.json()["code"] == 0
    assert captured["rag_calls"] == 1
    assert captured["search_calls"] == 0
    assert captured["rag_kwargs"]["user_id"] == user.id
    assert captured["rag_kwargs"]["doc_id"] == "doc_ready"
    assert captured["rag_kwargs"]["file_name"] == "python笔记.md"
    kwargs = captured["generate_kwargs"]
    assert kwargs["rag_context"].startswith("【资料1｜来源：python笔记.md")
    assert kwargs["search_context"] == ""
    assert "web_context" not in kwargs

    rows = (await db_session.execute(select(QuizSession))).scalars().all()
    assert len(rows) == 1
    assert rows[0].user_id == user.id
    assert rows[0].source_type == "knowledge"
    assert rows[0].doc_id == "doc_ready"
    assert rows[0].doc_file_name == "python笔记.md"
    assert rows[0].use_web_search is False


async def test_sync_generate_with_doc_id_and_web_supplement(client, db_session, monkeypatch):
    user = await make_user(db_session, "supplement-openid")
    await make_ready_doc(db_session, user_id=user.id)
    token = make_token(user.id, "supplement-openid")
    output = make_quiz_output()
    captured: dict = {"search_input": None}

    async def fake_rag_context(**kwargs) -> str:
        return "【资料1｜来源：python笔记.md】知识库内容"

    async def fake_search_context(user_input: str, **kwargs) -> str:
        captured["search_input"] = user_input
        return "联网补充内容"

    async def fake_generate_quiz(**kwargs):
        captured["generate_kwargs"] = kwargs
        return output

    monkeypatch.setattr(quiz_service, "fetch_rag_context", fake_rag_context)
    monkeypatch.setattr(quiz_service, "fetch_search_context", fake_search_context)
    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate",
        json={
            "user_input": "函数怎么定义",
            "doc_id": "doc_ready",
            "use_web_search": True,
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    assert captured["search_input"] == "函数怎么定义"
    kwargs = captured["generate_kwargs"]
    assert kwargs["rag_context"] == "【资料1｜来源：python笔记.md】知识库内容"
    assert kwargs["search_context"] == "联网补充内容"
    assert kwargs["web_context"] == "联网补充内容"

    session_row = (await db_session.execute(select(QuizSession))).scalar_one()
    await db_session.refresh(session_row)
    assert session_row.source_type == "knowledge_web"
    assert session_row.doc_id == "doc_ready"
    assert session_row.doc_file_name == "python笔记.md"
    assert session_row.use_web_search is True


async def test_sync_generate_doc_validation_errors(client, db_session, monkeypatch):
    user = await make_user(db_session, "validate-rag")
    other = await make_user(db_session, "other-rag")
    token = make_token(user.id, "validate-rag")
    headers = {"Authorization": f"Bearer {token}"}
    llm_called = False

    async def fake_generate_quiz(**kwargs):
        nonlocal llm_called
        llm_called = True
        return make_quiz_output()

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    # 登录用户引用不存在的文档
    resp = await client.post(
        "/api/v1/quiz/generate",
        json={"user_input": "主题", "doc_id": "doc_missing"},
        headers=headers,
    )
    assert resp.status_code == 400
    assert resp.json()["code"] == 4001
    assert resp.json()["message"] == "文档不存在或已过期，请重新上传"

    # processing 状态
    await make_ready_doc(
        db_session, user_id=user.id, doc_id="doc_processing", status="processing"
    )
    resp = await client.post(
        "/api/v1/quiz/generate",
        json={"user_input": "主题", "doc_id": "doc_processing"},
        headers=headers,
    )
    assert resp.status_code == 400
    assert resp.json()["message"] == "文档仍在解析中，请稍后重试"

    # failed 状态
    await make_ready_doc(
        db_session, user_id=user.id, doc_id="doc_failed", status="failed"
    )
    resp = await client.post(
        "/api/v1/quiz/generate",
        json={"user_input": "主题", "doc_id": "doc_failed"},
        headers=headers,
    )
    assert resp.status_code == 400
    assert resp.json()["message"] == "文档解析失败，无法用于出题，请重新上传"

    # 他人文档
    await make_ready_doc(db_session, user_id=other.id, doc_id="doc_other")
    resp = await client.post(
        "/api/v1/quiz/generate",
        json={"user_input": "主题", "doc_id": "doc_other"},
        headers=headers,
    )
    assert resp.status_code == 400
    assert resp.json()["message"] == "文档不存在或已过期，请重新上传"

    # 已过期文档
    await make_ready_doc(
        db_session,
        user_id=user.id,
        doc_id="doc_expired",
        expires_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    resp = await client.post(
        "/api/v1/quiz/generate",
        json={"user_input": "主题", "doc_id": "doc_expired"},
        headers=headers,
    )
    assert resp.status_code == 400
    assert resp.json()["message"] == "文档不存在或已过期，请重新上传"
    assert llm_called is False


async def test_sync_generate_rag_failure_does_not_fallback_to_web_or_llm(
    client, db_session, monkeypatch
):
    user = await make_user(db_session, "rag-fail")
    await make_ready_doc(db_session, user_id=user.id)
    token = make_token(user.id, "rag-fail")
    search_called = False
    llm_called = False

    async def fake_rag_context(**kwargs) -> str:
        raise KnowledgeBaseError("未在知识库中检索到与问题相关的内容")

    async def fake_search_context(*args, **kwargs) -> str:
        nonlocal search_called
        search_called = True
        return "联网资料"

    async def fake_generate_quiz(**kwargs):
        nonlocal llm_called
        llm_called = True
        return make_quiz_output()

    monkeypatch.setattr(quiz_service, "fetch_rag_context", fake_rag_context)
    monkeypatch.setattr(quiz_service, "fetch_search_context", fake_search_context)
    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    resp = await client.post(
        "/api/v1/quiz/generate",
        json={
            "user_input": "主题",
            "doc_id": "doc_ready",
            "use_web_search": True,
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 400
    assert resp.json()["code"] == 4001
    assert resp.json()["message"] == "未在知识库中检索到与问题相关的内容"
    assert search_called is False
    assert llm_called is False


async def test_async_generate_with_doc_id_persists_doc_fields_and_uses_rag(
    client, db_session, monkeypatch
):
    user = await make_user(db_session, "async-rag")
    await make_ready_doc(db_session, user_id=user.id)
    token = make_token(user.id, "async-rag")
    output = make_quiz_output()
    captured: dict = {}

    async def fake_rag_context(**kwargs) -> str:
        captured["rag_kwargs"] = kwargs
        captured["rag_calls"] = captured.get("rag_calls", 0) + 1
        return "【资料1｜来源：python笔记.md】知识库内容"

    async def fake_generate_quiz(**kwargs):
        captured["generate_kwargs"] = kwargs
        return output

    monkeypatch.setattr(quiz_service, "fetch_rag_context", fake_rag_context)
    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate/async",
        json={
            "user_input": "函数怎么定义",
            "question_count": 3,
            "difficulty": "easy",
            "doc_id": "doc_ready",
            "use_web_search": True,
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    task_id = response.json()["data"]["task_id"]
    final = await wait_for_task_final(client, task_id)
    assert final["status"] == "completed"
    assert captured["rag_calls"] == 1
    assert captured["generate_kwargs"]["rag_context"].startswith("【资料1")

    task_row = (
        await db_session.execute(select(QuizTask).where(QuizTask.task_id == task_id))
    ).scalar_one()
    await db_session.refresh(task_row)
    assert task_row.doc_id == "doc_ready"
    assert task_row.use_web_search is True

    session_row = (
        await db_session.execute(
            select(QuizSession).where(QuizSession.user_id == user.id)
        )
    ).scalar_one()
    await db_session.refresh(session_row)
    assert session_row.source_type == "knowledge_web"
    assert session_row.doc_id == "doc_ready"
    assert session_row.doc_file_name == "python笔记.md"
    assert session_row.use_web_search is True


async def test_async_generate_with_invalid_doc_rejected_without_task_row(
    client, db_session, monkeypatch
):
    user = await make_user(db_session, "async-invalid")
    token = make_token(user.id, "async-invalid")
    llm_called = False

    async def fake_generate_quiz(**kwargs):
        nonlocal llm_called
        llm_called = True
        return make_quiz_output()

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate/async",
        json={"user_input": "主题", "doc_id": "doc_missing"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 400
    assert response.json()["code"] == 4001
    assert llm_called is False
    rows = (await db_session.execute(select(QuizTask))).scalars().all()
    assert rows == []


async def test_async_active_duplicate_considers_doc_id_and_web_flag(
    client, db_session, monkeypatch
):
    user = await make_user(db_session, "dedupe-rag")
    await make_ready_doc(db_session, user_id=user.id, doc_id="doc_a")
    await make_ready_doc(db_session, user_id=user.id, doc_id="doc_b")
    token = make_token(user.id, "dedupe-rag")
    release = asyncio.Event()

    async def fake_rag_context(**kwargs) -> str:
        return "资料"

    async def fake_generate_quiz(**kwargs):
        await release.wait()
        return make_quiz_output()

    monkeypatch.setattr(quiz_service, "fetch_rag_context", fake_rag_context)
    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    headers = {"Authorization": f"Bearer {token}"}
    first = await client.post(
        "/api/v1/quiz/generate/async",
        json={"user_input": "主题", "doc_id": "doc_a"},
        headers=headers,
    )
    first_id = first.json()["data"]["task_id"]
    same = await client.post(
        "/api/v1/quiz/generate/async",
        json={"user_input": "主题", "doc_id": "doc_a"},
        headers=headers,
    )
    assert same.json()["data"]["task_id"] == first_id
    release.set()

    # 不同 doc_id 不会被误复用
    release.clear()
    second = await client.post(
        "/api/v1/quiz/generate/async",
        json={"user_input": "主题", "doc_id": "doc_b"},
        headers=headers,
    )
    assert second.status_code == 200
    assert second.json()["data"]["task_id"] != first_id
    release.set()
    await wait_for_task_final(client, first_id)


async def test_generate_quiz_retry_keeps_rag_context_and_drops_web_supplement(
    monkeypatch,
):
    output = make_quiz_output()
    calls: list[dict] = []

    async def fake_generate_quiz(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            raise LLMProviderResponseParseError(
                provider="deepseek", model="deepseek-chat", raw_error="bad json"
            )
        return output

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    result = await quiz_service._generate_quiz_with_retry(
        user_input="主题",
        question_count=3,
        difficulty="easy",
        rag_context="知识库资料",
        web_context="联网补充",
    )
    assert result is output
    assert len(calls) == 2
    assert calls[0]["rag_context"] == "知识库资料"
    assert calls[0]["web_context"] == "联网补充"
    assert calls[0]["search_context"] == "联网补充"
    assert calls[1]["rag_context"] == "知识库资料"
    assert calls[1]["web_context"] == ""
    assert calls[1]["search_context"] == ""

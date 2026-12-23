"""POST /api/v1/report/generate 集成测试（mock LLM，真实测试库）。"""

from __future__ import annotations

import asyncio

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.common.auth import create_admin_token, create_user_token
from app.core.config import settings
from app.db.models import AnswerRecord as AnswerRecordModel
from app.db.models import QuizSession, Report, User
from app.db.session import get_db
from app.llm.errors import LLMProviderTimeoutError
from app.main import app
from app.modules.report import repository as report_repository
from app.modules.report import service as report_service
from app.modules.report.llm_output_schemas import ReportOutput
from app.modules.report.schemas import ReportGenerateRequest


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


def make_question() -> dict:
    return {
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


def make_answer_records() -> list[dict]:
    return [
        {"question_id": "q1", "selected_answers": ["A"], "is_correct": True, "duration_ms": 4100},
        {"question_id": "q2", "selected_answers": ["B"], "is_correct": True, "duration_ms": 3000},
        {"question_id": "q3", "selected_answers": ["A"], "is_correct": False, "duration_ms": 5500},
        {"question_id": "q4", "selected_answers": ["A", "B"], "is_correct": True, "duration_ms": 8200},
        {"question_id": "q5", "selected_answers": ["B"], "is_correct": True, "duration_ms": 2100},
    ]


def make_payload(**overrides) -> dict:
    payload = {
        "quiz_id": "quiz_0123456789ab",
        "topic": "Python 函数基础",
        "questions": [make_question()],
        "answer_records": make_answer_records(),
    }
    payload.update(overrides)
    return payload


def make_report_output() -> ReportOutput:
    return ReportOutput(
        accuracy=80,
        mastered_points=["函数定义"],
        weak_points=["函数参数"],
        three_line_summary=["总结一", "总结二", "总结三"],
        advice=["复习函数参数", "多做练习"],
        share_quote="学习是最好的投资",
    )


async def make_user(db_session, openid: str = "test-openid-report") -> User:
    user = User(openid=openid)
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


async def make_quiz_session(
    db_session, quiz_id: str, user_id: int | None
) -> QuizSession:
    """answer_records/reports 的 quiz_id 外键指向 quiz_sessions(quiz_id)，先建会话行。"""
    quiz_session = QuizSession(
        quiz_id=quiz_id,
        user_id=user_id,
        title="Python 函数基础",
        summary="考察函数定义与调用",
        user_input="Python 函数",
        questions_json=[make_question()],
    )
    db_session.add(quiz_session)
    await db_session.commit()
    return quiz_session


@pytest.fixture
async def client(db_session):
    async def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c
    app.dependency_overrides.clear()


async def test_report_generate_guest_success_and_not_saved(
    client, db_session, monkeypatch
):
    output = make_report_output()
    called: dict = {}

    async def fake_generate_report(**kwargs):
        called.update(kwargs)
        return output

    monkeypatch.setattr(report_service, "generate_report", fake_generate_report)

    response = await client.post("/api/v1/report/generate", json=make_payload())

    assert response.status_code == 200
    body = response.json()
    assert set(body.keys()) == {"code", "message", "data"}
    assert body["code"] == 0
    assert body["message"] == "ok"
    assert body["data"] == output.model_dump()

    assert called["topic"] == "Python 函数基础"
    assert len(called["questions"]) == 1
    assert called["questions"][0].id == "q1"
    assert len(called["answer_records"]) == 5
    assert called["score_summary"] == {
        "total": 5,
        "correct": 4,
        "wrong": 1,
        "accuracy": 80,
        "avg_duration_ms": 4580,
    }

    records = (await db_session.execute(select(AnswerRecordModel))).scalars().all()
    reports = (await db_session.execute(select(Report))).scalars().all()
    assert records == []
    assert reports == []


async def test_report_generate_logged_in_persists_and_awards_xp(
    client, db_session, monkeypatch
):
    user = await make_user(db_session)
    await make_quiz_session(db_session, "quiz_0123456789ab", user.id)
    output = make_report_output()

    async def fake_generate_report(**kwargs):
        return output

    monkeypatch.setattr(report_service, "generate_report", fake_generate_report)

    response = await client.post(
        "/api/v1/report/generate",
        json=make_payload(),
        headers={"Authorization": f"Bearer {create_user_token(user.id)}"},
    )

    assert response.status_code == 200
    assert response.json()["data"] == output.model_dump()

    record = (
        await db_session.execute(
            select(AnswerRecordModel).where(AnswerRecordModel.quiz_id == "quiz_0123456789ab")
        )
    ).scalar_one()
    assert record.user_id == user.id
    assert record.records_json == make_answer_records()
    assert record.total_questions == 5
    assert record.correct_count == 4
    assert float(record.accuracy) == 80.0

    report = (
        await db_session.execute(
            select(Report).where(Report.quiz_id == "quiz_0123456789ab")
        )
    ).scalar_one()
    assert report.user_id == user.id
    assert report.report_json == output.model_dump()

    await db_session.refresh(user)
    assert user.total_xp == 10 + 4 * 2

    headers = {"Authorization": f"Bearer {create_user_token(user.id)}"}
    me = await client.get("/api/v1/users/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["data"]["quiz_count"] == 1
    assert me.json()["data"]["correct_count"] == 4
    assert me.json()["data"]["average_accuracy"] == 80
    history = await client.get("/api/v1/users/quizzes", headers=headers)
    assert history.status_code == 200
    assert history.json()["data"]["total"] == 1


async def test_report_generate_duplicate_quiz_id_returns_existing_without_llm(
    client, db_session, monkeypatch
):
    user = await make_user(db_session)
    await make_quiz_session(db_session, "quiz_0123456789ab", user.id)
    output = make_report_output()
    llm_calls = 0

    async def fake_generate_report(**kwargs):
        nonlocal llm_calls
        llm_calls += 1
        return output

    monkeypatch.setattr(report_service, "generate_report", fake_generate_report)
    headers = {"Authorization": f"Bearer {create_user_token(user.id)}"}

    first = await client.post(
        "/api/v1/report/generate", json=make_payload(), headers=headers
    )
    second = await client.post(
        "/api/v1/report/generate", json=make_payload(), headers=headers
    )

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json()["data"] == output.model_dump()
    assert llm_calls == 1

    records = (await db_session.execute(select(AnswerRecordModel))).scalars().all()
    reports = (await db_session.execute(select(Report))).scalars().all()
    assert len(records) == 1
    assert len(reports) == 1
    await db_session.refresh(user)
    assert user.total_xp == 10 + 4 * 2


@pytest.mark.parametrize(
    "token_factory",
    [lambda: "not-a-valid-token", lambda: create_admin_token(1)],
)
async def test_report_generate_invalid_or_admin_token_treated_as_guest(
    client, db_session, monkeypatch, token_factory
):
    user = await make_user(db_session)
    output = make_report_output()

    async def fake_generate_report(**kwargs):
        return output

    monkeypatch.setattr(report_service, "generate_report", fake_generate_report)

    response = await client.post(
        "/api/v1/report/generate",
        json=make_payload(),
        headers={"Authorization": f"Bearer {token_factory()}"},
    )

    assert response.status_code == 200
    records = (await db_session.execute(select(AnswerRecordModel))).scalars().all()
    reports = (await db_session.execute(select(Report))).scalars().all()
    assert records == []
    assert reports == []
    await db_session.refresh(user)
    assert user.total_xp == 0


async def test_report_generate_persist_failure_still_returns_success(
    client, db_session, monkeypatch
):
    """token 合法但 users 无对应行（无归属会话）：落库失败静默，不影响报告响应。"""
    output = make_report_output()

    async def fake_generate_report(**kwargs):
        return output

    monkeypatch.setattr(report_service, "generate_report", fake_generate_report)

    response = await client.post(
        "/api/v1/report/generate",
        json=make_payload(),
        headers={"Authorization": f"Bearer {create_user_token(999999)}"},
    )

    assert response.status_code == 200
    assert response.json()["data"] == output.model_dump()
    records = (await db_session.execute(select(AnswerRecordModel))).scalars().all()
    reports = (await db_session.execute(select(Report))).scalars().all()
    assert records == []
    assert reports == []


async def test_report_generate_xp_failure_rolls_back_all_writes(
    client, db_session, monkeypatch
):
    """报告写库或 XP 结算失败时，整组回滚，不留下 answer_records / reports / XP 部分数据。"""
    user = await make_user(db_session)
    await make_quiz_session(db_session, "quiz_0123456789ab", user.id)
    output = make_report_output()

    async def fake_generate_report(**kwargs):
        return output

    async def failing_add_xp(*args, **kwargs):
        raise RuntimeError("模拟 XP 写入失败")

    monkeypatch.setattr(report_service, "generate_report", fake_generate_report)
    monkeypatch.setattr(
        report_repository.user_repository, "add_user_xp_pending", failing_add_xp
    )

    response = await client.post(
        "/api/v1/report/generate",
        json=make_payload(),
        headers={"Authorization": f"Bearer {create_user_token(user.id)}"},
    )

    assert response.status_code == 200
    assert response.json()["data"] == output.model_dump()
    records = (await db_session.execute(select(AnswerRecordModel))).scalars().all()
    reports = (await db_session.execute(select(Report))).scalars().all()
    assert records == []
    assert reports == []
    await db_session.refresh(user)
    assert user.total_xp == 0


async def test_report_generate_heals_missing_report_for_existing_answer_record(
    client, db_session, monkeypatch
):
    """历史残留：已有 answer_records 但缺 reports，重试应补齐报告并只加一次 XP。"""
    user = await make_user(db_session)
    await make_quiz_session(db_session, "quiz_0123456789ab", user.id)
    db_session.add(
        AnswerRecordModel(
            quiz_id="quiz_0123456789ab",
            user_id=user.id,
            records_json=make_answer_records(),
            total_questions=5,
            correct_count=4,
            accuracy=80,
        )
    )
    await db_session.commit()
    output = make_report_output()

    async def fake_generate_report(**kwargs):
        return output

    monkeypatch.setattr(report_service, "generate_report", fake_generate_report)

    response = await client.post(
        "/api/v1/report/generate",
        json=make_payload(),
        headers={"Authorization": f"Bearer {create_user_token(user.id)}"},
    )

    assert response.status_code == 200
    assert response.json()["data"] == output.model_dump()
    records = (await db_session.execute(select(AnswerRecordModel))).scalars().all()
    reports = (await db_session.execute(select(Report))).scalars().all()
    assert len(records) == 1
    assert len(reports) == 1
    await db_session.refresh(user)
    assert user.total_xp == 10 + 4 * 2


async def test_report_generate_cross_user_isolation(
    client, db_session, monkeypatch
):
    """他人已完成同一 quiz_id 时：不返回他人报告、不覆盖数据、不重复加 XP。"""
    user_a = await make_user(db_session, openid="report-openid-a")
    user_b = await make_user(db_session, openid="report-openid-b")
    await make_quiz_session(db_session, "quiz_0123456789ab", user_a.id)
    output_a = make_report_output()
    output_b = make_report_output().model_copy(update={"share_quote": "B 自己生成的报告"})
    outputs = [output_a, output_b]

    async def fake_generate_report(**kwargs):
        # 两次调用返回不同结果，用以确认 user_b 没有拿到 user_a 的已存报告
        return outputs.pop(0)

    monkeypatch.setattr(report_service, "generate_report", fake_generate_report)

    first = await client.post(
        "/api/v1/report/generate",
        json=make_payload(),
        headers={"Authorization": f"Bearer {create_user_token(user_a.id)}"},
    )
    assert first.status_code == 200
    second = await client.post(
        "/api/v1/report/generate",
        json=make_payload(),
        headers={"Authorization": f"Bearer {create_user_token(user_b.id)}"},
    )
    assert second.status_code == 200
    assert second.json()["data"]["share_quote"] == "B 自己生成的报告"

    await db_session.refresh(user_a)
    await db_session.refresh(user_b)
    assert user_a.total_xp == 10 + 4 * 2
    assert user_b.total_xp == 0
    records = (await db_session.execute(select(AnswerRecordModel))).scalars().all()
    reports = (await db_session.execute(select(Report))).scalars().all()
    assert len(records) == 1
    assert len(reports) == 1
    assert reports[0].user_id == user_a.id


async def test_report_generate_concurrent_same_quiz_only_awards_xp_once(
    client, db_session, monkeypatch
):
    """并发提交同一 quiz_id：仅一次落库与 XP 结算，两个响应均为有效报告。"""
    user = await make_user(db_session)
    user_id = user.id
    await make_quiz_session(db_session, "quiz_0123456789ab", user_id)
    output = make_report_output()
    llm_started = 0
    both_started = asyncio.Event()

    async def fake_generate_report(**kwargs):
        nonlocal llm_started
        llm_started += 1
        if llm_started == 2:
            both_started.set()
        await asyncio.wait_for(both_started.wait(), timeout=5)
        return output

    monkeypatch.setattr(report_service, "generate_report", fake_generate_report)
    source_url = make_url(settings.database_url)
    test_url = source_url.set(database=f"{source_url.database}_test")
    engine = create_async_engine(test_url, future=True)
    req = ReportGenerateRequest.model_validate(make_payload())

    async def submit_once():
        async with AsyncSession(bind=engine, expire_on_commit=False) as session:
            return await report_service.handle_report_generate(
                session, req, user_id=user_id
            )

    try:
        results = await asyncio.gather(submit_once(), submit_once())
    finally:
        await engine.dispose()

    assert llm_started == 2
    assert [result.model_dump() for result in results] == [
        output.model_dump(),
        output.model_dump(),
    ]
    records = (await db_session.execute(select(AnswerRecordModel))).scalars().all()
    reports = (await db_session.execute(select(Report))).scalars().all()
    assert len(records) == 1
    assert len(reports) == 1
    await db_session.refresh(user)
    assert user.total_xp == 10 + 4 * 2


async def test_report_generate_empty_answer_records_allowed(
    client, db_session, monkeypatch
):
    output = make_report_output()
    called: dict = {}

    async def fake_generate_report(**kwargs):
        called.update(kwargs)
        return output

    monkeypatch.setattr(report_service, "generate_report", fake_generate_report)

    response = await client.post(
        "/api/v1/report/generate", json=make_payload(answer_records=[])
    )

    assert response.status_code == 200
    assert called["score_summary"] == {
        "total": 0,
        "correct": 0,
        "wrong": 0,
        "accuracy": 0,
        "avg_duration_ms": 0,
    }


async def test_report_generate_llm_failure_returns_5004(
    client, db_session, monkeypatch
):
    async def failing_generate_report(**kwargs):
        raise RuntimeError("模型超时")

    monkeypatch.setattr(report_service, "generate_report", failing_generate_report)

    response = await client.post("/api/v1/report/generate", json=make_payload())

    assert_error_response(
        response,
        status_code=500,
        code=5004,
        message="报告生成失败：模型超时",
    )


async def test_report_generate_llm_provider_error_does_not_leak_raw_detail(
    client, db_session, monkeypatch
):
    async def failing_generate_report(**kwargs):
        raise LLMProviderTimeoutError(
            provider="deepseek",
            model="deepseek-chat",
            raw_error="secret upstream detail",
        )

    monkeypatch.setattr(report_service, "generate_report", failing_generate_report)

    response = await client.post("/api/v1/report/generate", json=make_payload())

    assert_error_response(
        response,
        status_code=500,
        code=5004,
        message="报告生成失败：大模型调用超时",
    )
    assert "secret upstream detail" not in response.text


@pytest.mark.parametrize(
    "payload",
    [
        {},
        make_payload(topic=None),
        make_payload(questions=None),
        make_payload(answer_records=None),
        make_payload(questions=[{**make_question(), "type": "unknown"}]),
        make_payload(
            answer_records=[
                {"question_id": "q1", "selected_answers": ["A"], "is_correct": True, "duration_ms": -1}
            ]
        ),
        make_payload(
            answer_records=[{"question_id": "q1", "selected_answers": ["A"]}]
        ),
    ],
)
async def test_report_generate_request_validation_returns_422(
    client, db_session, monkeypatch, payload
):
    llm_called = False

    async def fake_generate_report(**kwargs):
        nonlocal llm_called
        llm_called = True
        return make_report_output()

    monkeypatch.setattr(report_service, "generate_report", fake_generate_report)

    response = await client.post("/api/v1/report/generate", json=payload)

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == 4220
    assert body["message"] == "请求参数校验失败"
    assert body["data"]["errors"]
    assert body["trace_id"] == response.headers["x-trace-id"]
    assert llm_called is False

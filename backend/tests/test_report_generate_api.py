"""POST /api/v1/report/generate 集成测试（mock LLM，真实测试库）。"""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.common.auth import create_admin_token, create_user_token
from app.db.models import AnswerRecord as AnswerRecordModel
from app.db.models import QuizSession, Report, User
from app.db.session import get_db
from app.llm.errors import LLMProviderTimeoutError
from app.main import app
from app.modules.report import service as report_service
from app.modules.report.llm_output_schemas import ReportOutput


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


async def test_report_generate_duplicate_quiz_id_silently_ignored(
    client, db_session, monkeypatch
):
    user = await make_user(db_session)
    await make_quiz_session(db_session, "quiz_0123456789ab", user.id)
    output = make_report_output()

    async def fake_generate_report(**kwargs):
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
    """token 合法但 users 无对应行（外键失败）：落库失败静默，不影响报告响应。"""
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

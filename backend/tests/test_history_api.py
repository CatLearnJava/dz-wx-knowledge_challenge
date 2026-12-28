"""闯关历史接口集成测试：GET /users/quizzes、/users/quizzes/{quiz_id} 与 /users/me 统计。"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from httpx import ASGITransport, AsyncClient

from app.common.auth import create_admin_token, create_user_token
from app.db.models import AnswerRecord as AnswerRecordModel
from app.db.models import QuizSession, Report, User
from app.db.session import get_db
from app.main import app


def assert_error_response(response, *, status_code: int, code: int, message: str) -> None:
    """统一错误契约：{code, message, data, trace_id} + 响应头 trace_id/耗时。"""
    assert response.status_code == status_code
    trace_id = response.headers.get("x-trace-id")
    assert trace_id
    assert response.json() == {
        "code": code,
        "message": message,
        "data": None,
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
        "image_url": None,
    }


def make_answer_records(is_correct: bool = True) -> list[dict]:
    return [
        {
            "question_id": "q1",
            "selected_answers": ["A"] if is_correct else ["B"],
            "is_correct": is_correct,
            "duration_ms": 2000,
        }
    ]


def make_report_json() -> dict:
    return {
        "accuracy": 80,
        "mastered_points": ["函数定义"],
        "weak_points": ["函数参数"],
        "three_line_summary": ["总结一", "总结二", "总结三"],
        "advice": ["复习函数参数"],
        "share_quote": "学习是最好的投资",
    }


async def make_user(db_session, openid: str) -> User:
    user = User(openid=openid, username=openid, nickname=openid)
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


async def make_completed_quiz(
    db_session,
    *,
    quiz_id: str,
    user_id: int | None,
    title: str = "Python 函数基础",
    accuracy: int = 80,
    total_questions: int = 5,
    correct_count: int = 4,
    created_at: datetime | None = None,
    source_type: str = "web",
    doc_id: str | None = None,
    doc_file_name: str | None = None,
    use_web_search: bool = False,
    user_input: str = "Python 函数基础",
) -> None:
    quiz_session = QuizSession(
        quiz_id=quiz_id,
        user_id=user_id,
        title=title,
        summary="考察函数定义与调用",
        user_input=user_input,
        source_type=source_type,
        doc_id=doc_id,
        doc_file_name=doc_file_name,
        use_web_search=use_web_search,
        questions_json=[make_question()],
        created_at=created_at or datetime.now(timezone.utc),
    )
    db_session.add(quiz_session)
    await db_session.flush()
    db_session.add(
        AnswerRecordModel(
            quiz_id=quiz_id,
            user_id=user_id,
            records_json=make_answer_records(),
            total_questions=total_questions,
            correct_count=correct_count,
            accuracy=accuracy,
        )
    )
    db_session.add(
        Report(quiz_id=quiz_id, user_id=user_id, report_json=make_report_json())
    )
    await db_session.commit()


async def make_quiz_session_row(
    db_session, *, quiz_id: str, user_id: int | None, title: str = "未完成局"
) -> None:
    db_session.add(
        QuizSession(
            quiz_id=quiz_id,
            user_id=user_id,
            title=title,
            summary="未完成",
            user_input="未完成",
            questions_json=[make_question()],
        )
    )
    await db_session.commit()


@pytest.fixture
async def client(db_session):
    async def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c
    app.dependency_overrides.clear()


async def test_history_requires_token(client, db_session):
    response = await client.get("/api/v1/users/quizzes")
    assert_error_response(response, status_code=401, code=4010, message="未登录或登录已过期")

    response = await client.get("/api/v1/users/quizzes/quiz_xxx")
    assert_error_response(response, status_code=401, code=4010, message="未登录或登录已过期")


async def test_history_rejects_admin_token(client, db_session):
    admin_id = 1
    response = await client.get(
        "/api/v1/users/quizzes",
        headers={"Authorization": f"Bearer {create_admin_token(admin_id)}"},
    )
    assert_error_response(response, status_code=401, code=4010, message="无效的登录凭证")


async def test_history_list_filters_completed_and_paginates(client, db_session):
    user = await make_user(db_session, "student-history")
    other = await make_user(db_session, "other-history")
    token = create_user_token(user.id)

    early = datetime(2026, 1, 1, 1, 0, 0, tzinfo=timezone.utc)
    late = datetime(2026, 1, 2, 1, 30, 0, tzinfo=timezone.utc)
    await make_completed_quiz(
        db_session,
        quiz_id="quiz_early",
        user_id=user.id,
        title="函数基础",
        accuracy=60,
        total_questions=5,
        correct_count=3,
        created_at=early,
    )
    await make_completed_quiz(
        db_session,
        quiz_id="quiz_late",
        user_id=user.id,
        title="列表进阶",
        accuracy=80,
        total_questions=5,
        correct_count=4,
        created_at=late,
    )
    # 未完成局：只有 quiz_sessions，不应出现在历史中
    await make_quiz_session_row(db_session, quiz_id="quiz_unfinished", user_id=user.id)
    # 只有答题记录无报告：不应出现
    await make_quiz_session_row(db_session, quiz_id="quiz_no_report", user_id=user.id)
    db_session.add(
        AnswerRecordModel(
            quiz_id="quiz_no_report",
            user_id=user.id,
            records_json=make_answer_records(),
            total_questions=1,
            correct_count=1,
            accuracy=100,
        )
    )
    await db_session.commit()
    # 其他用户、游客的完成局：不应出现
    await make_completed_quiz(
        db_session, quiz_id="quiz_other", user_id=other.id, title="别人的"
    )
    await make_completed_quiz(
        db_session, quiz_id="quiz_guest", user_id=None, title="游客的"
    )

    headers = {"Authorization": f"Bearer {token}"}
    response = await client.get(
        "/api/v1/users/quizzes?page=1&page_size=1", headers=headers
    )
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 0
    data = body["data"]
    assert data["total"] == 2
    assert data["page"] == 1
    assert data["page_size"] == 1
    assert data["items"] == [
        {
            "quiz_id": "quiz_late",
            "title": "列表进阶",
            "accuracy": 80.0,
            "question_count": 5,
            "source_type": "web",
            "created_at": "2026-01-02 09:30:00",
        }
    ]

    response = await client.get(
        "/api/v1/users/quizzes?page=2&page_size=1", headers=headers
    )
    data = response.json()["data"]
    assert data["total"] == 2
    assert [item["quiz_id"] for item in data["items"]] == ["quiz_early"]
    assert data["items"][0]["created_at"] == "2026-01-01 09:00:00"

    # 默认分页参数
    response = await client.get("/api/v1/users/quizzes", headers=headers)
    data = response.json()["data"]
    assert data["page"] == 1
    assert data["page_size"] == 10
    assert [item["quiz_id"] for item in data["items"]] == ["quiz_late", "quiz_early"]
    # 超出范围返回空列表但总数正确
    data = (await client.get("/api/v1/users/quizzes?page=9&page_size=10", headers=headers)).json()["data"]
    assert data["items"] == []
    assert data["total"] == 2


async def test_history_list_validates_pagination(client, db_session):
    user = await make_user(db_session, "student-pagination")
    headers = {"Authorization": f"Bearer {create_user_token(user.id)}"}

    for query in ("page=0", "page_size=0", "page_size=51"):
        response = await client.get(f"/api/v1/users/quizzes?{query}", headers=headers)
        assert response.status_code == 422


async def test_history_detail_success_and_ownership(client, db_session):
    owner = await make_user(db_session, "student-detail")
    other = await make_user(db_session, "other-detail")
    await make_completed_quiz(
        db_session,
        quiz_id="quiz_detail",
        user_id=owner.id,
        title="Python 函数基础",
        created_at=datetime(2026, 1, 3, 2, 0, 0, tzinfo=timezone.utc),
    )
    await make_completed_quiz(db_session, quiz_id="quiz_other_detail", user_id=other.id)
    await make_quiz_session_row(db_session, quiz_id="quiz_incomplete", user_id=owner.id)

    headers = {"Authorization": f"Bearer {create_user_token(owner.id)}"}
    response = await client.get("/api/v1/users/quizzes/quiz_detail", headers=headers)
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["quiz_id"] == "quiz_detail"
    assert data["title"] == "Python 函数基础"
    assert data["summary"] == "考察函数定义与调用"
    assert data["user_input"] == "Python 函数基础"
    assert data["source_type"] == "web"
    assert data["doc_id"] is None
    assert data["doc_file_name"] is None
    assert data["use_web_search"] is False
    assert data["questions"] == [make_question()]
    assert data["answer_records"] == make_answer_records()
    assert data["report"] == make_report_json()
    assert data["created_at"] == "2026-01-03 10:00:00"

    # 他人记录、未完成记录、不存在记录统一 404 / 4040
    for quiz_id in ("quiz_other_detail", "quiz_incomplete", "quiz_missing"):
        response = await client.get(
            f"/api/v1/users/quizzes/{quiz_id}", headers=headers
        )
        assert_error_response(
            response, status_code=404, code=4040, message="闯关记录不存在"
        )

    # 他人查看 owner 的记录同样 404
    other_headers = {"Authorization": f"Bearer {create_user_token(other.id)}"}
    response = await client.get(
        "/api/v1/users/quizzes/quiz_detail", headers=other_headers
    )
    assert_error_response(
        response, status_code=404, code=4040, message="闯关记录不存在"
    )


async def test_history_returns_knowledge_source_metadata(client, db_session):
    """历史列表返回来源徽标类型，详情返回 doc_id/use_web_search 供“再来一组”复用文档。"""
    user = await make_user(db_session, "student-source")
    token = create_user_token(user.id)
    headers = {"Authorization": f"Bearer {token}"}
    await make_completed_quiz(
        db_session,
        quiz_id="quiz_kb_web",
        user_id=user.id,
        title="Vue3 响应式基础",
        source_type="knowledge_web",
        doc_id="doc_vue3",
        doc_file_name="vue3学习笔记.md",
        use_web_search=True,
        user_input="请基于我上传的知识库文档《vue3学习笔记.md》生成一套闯关题",
        created_at=datetime(2026, 1, 4, 1, 0, 0, tzinfo=timezone.utc),
    )

    response = await client.get("/api/v1/users/quizzes", headers=headers)
    assert response.status_code == 200
    items = response.json()["data"]["items"]
    assert items[0]["quiz_id"] == "quiz_kb_web"
    assert items[0]["source_type"] == "knowledge_web"

    detail = await client.get("/api/v1/users/quizzes/quiz_kb_web", headers=headers)
    assert detail.status_code == 200
    data = detail.json()["data"]
    assert data["source_type"] == "knowledge_web"
    assert data["doc_id"] == "doc_vue3"
    assert data["doc_file_name"] == "vue3学习笔记.md"
    assert data["use_web_search"] is True


async def test_users_me_includes_quiz_stats(client, db_session):
    user = await make_user(db_session, "student-stats")
    other = await make_user(db_session, "other-stats")
    await make_completed_quiz(
        db_session,
        quiz_id="quiz_stats_1",
        user_id=user.id,
        accuracy=80,
        correct_count=4,
    )
    await make_completed_quiz(
        db_session,
        quiz_id="quiz_stats_2",
        user_id=user.id,
        accuracy=60,
        correct_count=3,
    )
    # 不算入统计：未完成局、只有答题无报告、他人局
    await make_quiz_session_row(db_session, quiz_id="quiz_stats_unfinished", user_id=user.id)
    await make_quiz_session_row(db_session, quiz_id="quiz_stats_no_report", user_id=user.id)
    db_session.add(
        AnswerRecordModel(
            quiz_id="quiz_stats_no_report",
            user_id=user.id,
            records_json=make_answer_records(),
            total_questions=1,
            correct_count=1,
            accuracy=100,
        )
    )
    await db_session.commit()
    await make_completed_quiz(
        db_session, quiz_id="quiz_stats_other", user_id=other.id, accuracy=100, correct_count=5
    )

    headers = {"Authorization": f"Bearer {create_user_token(user.id)}"}
    response = await client.get("/api/v1/users/me", headers=headers)
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["id"] == user.id
    assert data["quiz_count"] == 2
    assert data["correct_count"] == 7
    assert data["average_accuracy"] == 70

    # 其他用户只统计自己的 1 条
    other_headers = {"Authorization": f"Bearer {create_user_token(other.id)}"}
    data = (await client.get("/api/v1/users/me", headers=other_headers)).json()["data"]
    assert data["quiz_count"] == 1
    assert data["correct_count"] == 5
    assert data["average_accuracy"] == 100

    # 无记录用户返回 0 / 0 / 0
    fresh_user = await make_user(db_session, "fresh-stats")
    fresh_headers = {"Authorization": f"Bearer {create_user_token(fresh_user.id)}"}
    data = (await client.get("/api/v1/users/me", headers=fresh_headers)).json()["data"]
    assert data["quiz_count"] == 0
    assert data["correct_count"] == 0
    assert data["average_accuracy"] == 0

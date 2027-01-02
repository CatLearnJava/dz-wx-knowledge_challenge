"""T16 题目 AI 配图：生图服务单元测试 + 出题接口集成测试（mock 外部 DashScope/下载/COS）。"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.config import settings
from app.db.models import ImageGenerationLog, QuizSession, QuizTask, User
from app.db.session import get_db
from app.main import app
from app.modules.image import repository as image_repository
from app.modules.image import service as image_service
from app.modules.quiz import service as quiz_service
from app.modules.quiz.llm_output_schemas import QuizOutput
from app.modules.quiz.schemas import Question


def make_question(qid: str = "q1", stem: str = "Python 中用于定义函数的关键字是？") -> Question:
    return Question(
        id=qid,
        type="single",
        stem=stem,
        options=[
            {"key": "A", "text": "def"},
            {"key": "B", "text": "func"},
        ],
        answer=["A"],
        explanation="def 用于定义函数。",
        knowledge_point="函数定义",
        difficulty="easy",
    )


def make_quiz_output(question_count: int = 2) -> QuizOutput:
    return QuizOutput(
        title="Python 函数基础",
        summary="考察函数定义与调用",
        questions=[make_question(f"q{i}") for i in range(1, question_count + 1)],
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


async def insert_usage_log(
    db_session,
    *,
    user_id: int,
    created_at: datetime | None = None,
) -> ImageGenerationLog:
    log = ImageGenerationLog(
        user_id=user_id,
        quiz_id="quiz_old",
        question_id="q1",
        image_url="https://cos.example.com/old.png",
    )
    if created_at is not None:
        log.created_at = created_at
    db_session.add(log)
    await db_session.commit()
    return log


def stub_image_pipeline(monkeypatch, *, uploaded_keys: list[str] | None = None):
    """mock 掉 DashScope 调用、临时图下载与 COS 上传，返回永久 URL。"""

    def fake_call_image_model_sync(prompt: str) -> str:
        return "https://temp.example.com/generated.png"

    async def fake_download_image(url: str) -> bytes:
        return b"fake-image-bytes"

    async def fake_upload_bytes(
        data: bytes, key: str, content_type: str = "application/octet-stream"
    ) -> str:
        if uploaded_keys is not None:
            uploaded_keys.append(key)
        return f"https://cos.example.com/{key}"

    monkeypatch.setattr(image_service, "_call_image_model_sync", fake_call_image_model_sync)
    monkeypatch.setattr(image_service, "_download_image", fake_download_image)
    monkeypatch.setattr(image_service, "upload_bytes", fake_upload_bytes)


def test_build_image_prompt_contains_knowledge_point_and_stem():
    prompt = image_service.build_image_prompt(make_question())

    assert "函数定义" in prompt
    assert "Python 中用于定义函数的关键字是？" in prompt
    assert "不要出现任何文字" in prompt


def test_derive_image_base_url_from_compatible_mode():
    assert (
        image_service._derive_image_base_url(
            "https://dashscope.aliyuncs.com/compatible-mode/v1"
        )
        == "https://dashscope.aliyuncs.com/api/v1"
    )
    assert (
        image_service._derive_image_base_url("https://custom.example.com/api/v1")
        == "https://custom.example.com/api/v1"
    )


async def test_generate_image_for_question_uploads_to_cos(monkeypatch):
    uploaded_keys: list[str] = []
    stub_image_pipeline(monkeypatch, uploaded_keys=uploaded_keys)

    url = await image_service.generate_image_for_question(make_question(), "quiz_abc123")

    assert url is not None
    assert url.startswith("https://cos.example.com/quiz-images/quiz_abc123/q1_")
    assert url.endswith(".png")
    assert uploaded_keys == [url.removeprefix("https://cos.example.com/")]


async def test_generate_image_for_question_swallows_errors(monkeypatch):
    def boom(prompt: str) -> str:
        raise RuntimeError("生图失败：InvalidApiKey")

    monkeypatch.setattr(image_service, "_call_image_model_sync", boom)

    assert await image_service.generate_image_for_question(make_question(), "quiz_x") is None


async def test_repository_counts_only_today_logs(db_session):
    user = await make_user(db_session)
    now = datetime.now(timezone.utc)
    await insert_usage_log(db_session, user_id=user.id, created_at=now - timedelta(days=2))
    await insert_usage_log(db_session, user_id=user.id)

    assert await image_repository.get_today_usage_count(db_session, user.id) == 1
    assert await image_repository.get_today_usage_count(db_session, user.id + 1) == 0


async def test_generate_images_guest_returns_login_notice(db_session, session_factory):
    image_map, notice, failed_ids = await image_service.generate_images_for_quiz(
        [make_question()], None, "quiz_guest", session_factory=session_factory
    )

    assert image_map == {}
    assert notice == "登录后才能使用生成图片功能，本次出题未生成配图"
    assert failed_ids == []


async def test_generate_images_quota_exhausted(
    db_session, session_factory, monkeypatch
):
    monkeypatch.setattr(settings, "image_gen_daily_limit", 1)
    user = await make_user(db_session)
    await insert_usage_log(db_session, user_id=user.id)
    called = False

    async def fake_generate_image_for_question(question, quiz_id):
        nonlocal called
        called = True
        return "https://cos.example.com/should-not-happen.png"

    monkeypatch.setattr(
        image_service, "generate_image_for_question", fake_generate_image_for_question
    )

    image_map, notice, failed_ids = await image_service.generate_images_for_quiz(
        [make_question()], user.id, "quiz_quota", session_factory=session_factory
    )

    assert image_map == {}
    assert notice == "今日生成图片次数已用完（1 张/天），本次出题未生成配图"
    assert failed_ids == []
    assert called is False


async def test_generate_images_partial_quota_and_logs(
    db_session, session_factory, monkeypatch
):
    monkeypatch.setattr(settings, "image_gen_daily_limit", 1)
    user = await make_user(db_session)
    stub_image_pipeline(monkeypatch)

    image_map, notice, failed_ids = await image_service.generate_images_for_quiz(
        [make_question("q1"), make_question("q2")],
        user.id,
        "quiz_partial",
        session_factory=session_factory,
    )

    assert list(image_map.keys()) == ["q1"]
    assert notice == "今日生图额度剩余 1 张，已为前 1 题生成配图，其余题目未配图"
    assert failed_ids == []

    logs = (
        await db_session.execute(
            select(ImageGenerationLog).where(ImageGenerationLog.user_id == user.id)
        )
    ).scalars().all()
    assert len(logs) == 1
    assert logs[0].quiz_id == "quiz_partial"
    assert logs[0].question_id == "q1"
    assert logs[0].image_url == image_map["q1"]


async def test_generate_images_limits_concurrency(
    db_session, session_factory, monkeypatch
):
    monkeypatch.setattr(settings, "image_gen_daily_limit", 20)
    monkeypatch.setattr(settings, "image_gen_max_concurrency", 2)
    user = await make_user(db_session)

    current = 0
    peak = 0

    async def fake_generate_image_for_question(question, quiz_id):
        nonlocal current, peak
        current += 1
        peak = max(peak, current)
        await asyncio.sleep(0.02)
        current -= 1
        return f"https://cos.example.com/{question.id}.png"

    monkeypatch.setattr(
        image_service, "generate_image_for_question", fake_generate_image_for_question
    )

    image_map, notice, failed_ids = await image_service.generate_images_for_quiz(
        [make_question(f"q{i}") for i in range(1, 5)],
        user.id,
        "quiz_concurrency",
        session_factory=session_factory,
    )

    assert notice is None
    assert failed_ids == []
    assert set(image_map.keys()) == {"q1", "q2", "q3", "q4"}
    assert peak <= 2


async def test_generate_images_skips_failed_question_without_log(
    db_session, session_factory, monkeypatch
):
    monkeypatch.setattr(settings, "image_gen_daily_limit", 20)
    user = await make_user(db_session)

    async def fake_generate_image_for_question(question, quiz_id):
        if question.id == "q2":
            return None
        return f"https://cos.example.com/{question.id}.png"

    monkeypatch.setattr(
        image_service, "generate_image_for_question", fake_generate_image_for_question
    )

    image_map, notice, failed_ids = await image_service.generate_images_for_quiz(
        [make_question("q1"), make_question("q2")],
        user.id,
        "quiz_partial_fail",
        session_factory=session_factory,
    )

    assert image_map == {"q1": "https://cos.example.com/q1.png"}
    assert notice is None
    assert failed_ids == ["q2"]
    logs = (
        await db_session.execute(
            select(ImageGenerationLog).where(ImageGenerationLog.user_id == user.id)
        )
    ).scalars().all()
    assert [log.question_id for log in logs] == ["q1"]


# ---- 出题接口集成测试 ----


@pytest.fixture(autouse=True)
def _stub_web_search(monkeypatch):
    """默认关闭真实联网搜索，避免单测访问外部 Tavily。"""

    async def fake_fetch_search_context(user_input: str, **kwargs) -> str:
        return ""

    monkeypatch.setattr(quiz_service, "fetch_search_context", fake_fetch_search_context)


@pytest.fixture(autouse=True)
def _use_test_session_factory(monkeypatch, session_factory):
    """生图配额查询/流水写入与后台任务自建会话：统一替换为真实测试库会话工厂。"""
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
    last_data: dict | None = None
    while time.monotonic() < deadline:
        response = await client.get(f"/api/v1/quiz/task/{task_id}")
        assert response.status_code == 200
        last_data = response.json()["data"]
        if last_data["status"] in ("completed", "failed"):
            return last_data
        await asyncio.sleep(0.02)
    raise AssertionError(f"异步任务未在 {timeout}s 内完成：{last_data}")


async def test_sync_generate_images_applies_urls_and_persists(
    client, db_session, monkeypatch
):
    user = await make_user(db_session)
    output = make_quiz_output(2)

    async def fake_generate_quiz(**kwargs):
        return output

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)
    stub_image_pipeline(monkeypatch)

    response = await client.post(
        "/api/v1/quiz/generate",
        json={"user_input": "Python 函数", "generate_images": True},
        headers={"Authorization": f"Bearer {make_token(user.id)}"},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["image_notice"] is None
    assert all(q["image_url"] for q in data["questions"])
    assert data["questions"][0]["image_url"].startswith("https://cos.example.com/")

    session_row = (
        await db_session.execute(
            select(QuizSession).where(QuizSession.quiz_id == data["quiz_id"])
        )
    ).scalar_one()
    assert all(q["image_url"] for q in session_row.questions_json)

    logs = (
        await db_session.execute(
            select(ImageGenerationLog).where(ImageGenerationLog.user_id == user.id)
        )
    ).scalars().all()
    assert len(logs) == 2


async def test_sync_generate_images_quota_notice_keeps_quiz(
    client, db_session, monkeypatch
):
    monkeypatch.setattr(settings, "image_gen_daily_limit", 1)
    user = await make_user(db_session)
    await insert_usage_log(db_session, user_id=user.id)

    async def fake_generate_quiz(**kwargs):
        return make_quiz_output(2)

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)

    response = await client.post(
        "/api/v1/quiz/generate",
        json={"user_input": "Python 函数", "generate_images": True},
        headers={"Authorization": f"Bearer {make_token(user.id)}"},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["image_notice"] == "今日生成图片次数已用完（1 张/天），本次出题未生成配图"
    assert all(q["image_url"] is None for q in data["questions"])
    # 额度不足属于未尝试生图，不应标记为生图失败
    assert all(q["image_failed"] is False for q in data["questions"])


async def test_sync_generate_images_failure_does_not_block_quiz(
    client, db_session, monkeypatch
):
    user = await make_user(db_session)

    async def fake_generate_quiz(**kwargs):
        return make_quiz_output(1)

    def boom(prompt: str) -> str:
        raise RuntimeError("生图失败：InvalidApiKey")

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)
    monkeypatch.setattr(image_service, "_call_image_model_sync", boom)

    response = await client.post(
        "/api/v1/quiz/generate",
        json={"user_input": "Python 函数", "generate_images": True},
        headers={"Authorization": f"Bearer {make_token(user.id)}"},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["image_notice"] is None
    assert data["questions"][0]["image_url"] is None
    assert data["questions"][0]["image_failed"] is True

    session_row = (
        await db_session.execute(
            select(QuizSession).where(QuizSession.quiz_id == data["quiz_id"])
        )
    ).scalar_one()
    assert session_row.questions_json[0]["image_failed"] is True


async def test_sync_generate_images_partial_failure_marks_only_failed_question(
    client, db_session, monkeypatch
):
    user = await make_user(db_session)

    async def fake_generate_quiz(**kwargs):
        return make_quiz_output(2)

    async def fake_generate_image_for_question(question, quiz_id):
        if question.id == "q2":
            return None
        return f"https://cos.example.com/{question.id}.png"

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)
    monkeypatch.setattr(
        image_service, "generate_image_for_question", fake_generate_image_for_question
    )

    response = await client.post(
        "/api/v1/quiz/generate",
        json={"user_input": "Python 函数", "generate_images": True},
        headers={"Authorization": f"Bearer {make_token(user.id)}"},
    )

    assert response.status_code == 200
    questions = response.json()["data"]["questions"]
    assert questions[0]["image_url"] == "https://cos.example.com/q1.png"
    assert questions[0]["image_failed"] is False
    assert questions[1]["image_url"] is None
    assert questions[1]["image_failed"] is True


async def test_async_generate_images_completes_with_urls(
    client, db_session, monkeypatch
):
    user = await make_user(db_session)

    async def fake_generate_quiz(**kwargs):
        return make_quiz_output(1)

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)
    stub_image_pipeline(monkeypatch)

    response = await client.post(
        "/api/v1/quiz/generate/async",
        json={"user_input": "Python 函数", "generate_images": True},
        headers={"Authorization": f"Bearer {make_token(user.id)}"},
    )
    assert response.status_code == 200
    task_id = response.json()["data"]["task_id"]

    final = await wait_for_task_final(client, task_id)
    assert final["status"] == "completed"
    assert final["result"]["image_notice"] is None
    assert final["result"]["questions"][0]["image_url"].startswith(
        "https://cos.example.com/"
    )
    assert final["result"]["questions"][0]["image_failed"] is False

    task = (
        await db_session.execute(select(QuizTask).where(QuizTask.task_id == task_id))
    ).scalar_one()
    assert task.generate_images is True


async def test_async_duplicate_reuse_considers_generate_images(
    client, db_session, monkeypatch
):
    user = await make_user(db_session)
    started = asyncio.Event()
    release = asyncio.Event()

    async def fake_generate_quiz(**kwargs):
        started.set()
        await release.wait()
        return make_quiz_output(1)

    monkeypatch.setattr(quiz_service, "generate_quiz", fake_generate_quiz)
    stub_image_pipeline(monkeypatch)
    payload = {"user_input": "Python 函数", "question_count": 3, "difficulty": "easy"}
    headers = {"Authorization": f"Bearer {make_token(user.id)}"}

    first = await client.post(
        "/api/v1/quiz/generate/async",
        json={**payload, "generate_images": False},
        headers=headers,
    )
    assert first.status_code == 200
    task_a = first.json()["data"]["task_id"]
    await asyncio.wait_for(started.wait(), timeout=2)

    # 相同输入但配图开关不同：不复用进行中的旧任务
    second = await client.post(
        "/api/v1/quiz/generate/async",
        json={**payload, "generate_images": True},
        headers=headers,
    )
    assert second.status_code == 200
    task_b = second.json()["data"]["task_id"]
    assert task_b != task_a

    release.set()
    assert (await wait_for_task_final(client, task_a))["status"] == "completed"
    assert (await wait_for_task_final(client, task_b))["status"] == "completed"

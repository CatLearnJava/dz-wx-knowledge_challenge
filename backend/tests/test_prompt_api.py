"""后台 Prompt 查看接口集成测试（真实测试库 + 管理员鉴权）。"""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from app.common.auth import create_admin_token, create_user_token
from app.db.models import AdminUser, User
from app.db.session import get_db
from app.main import app


async def make_admin(db_session) -> AdminUser:
    admin = AdminUser(
        username="admin",
        password_hash="unused-in-token-test",
        is_active=True,
    )
    db_session.add(admin)
    await db_session.commit()
    await db_session.refresh(admin)
    return admin


async def make_user(db_session) -> User:
    user = User(openid="openid-prompt-api")
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest.fixture
async def client(db_session):
    async def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c
    app.dependency_overrides.clear()


async def test_prompt_list_requires_admin_token(client, db_session):
    response = await client.get("/api/v1/admin/prompts")
    assert response.status_code == 401
    assert response.json()["code"] == 4010

    user = await make_user(db_session)
    response = await client.get(
        "/api/v1/admin/prompts",
        headers={"Authorization": f"Bearer {create_user_token(user.id)}"},
    )
    assert response.status_code == 401
    assert response.json()["code"] == 4010


async def test_prompt_list_returns_summaries(client, db_session):
    admin = await make_admin(db_session)

    response = await client.get(
        "/api/v1/admin/prompts",
        headers={"Authorization": f"Bearer {create_admin_token(admin.id)}"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 0
    data = body["data"]
    assert data == [
        {
            "prompt_id": "quiz_generate",
            "name": "同步出题 Prompt",
            "scenario": "quiz_generate",
            "version": "v1",
            "description": "根据用户输入学习内容生成闯关答题题目（迁移自 T02 内联 Prompt）。",
            "required_variables": ["user_input", "question_count", "difficulty"],
        },
        {
            "prompt_id": "quiz_generate",
            "name": "同步出题 Prompt（联网搜索增强）",
            "scenario": "quiz_generate",
            "version": "v2",
            "description": "在 v1 基础上支持注入联网搜索参考资料，优先基于资料出题（T13）。",
            "required_variables": [
                "user_input",
                "question_count",
                "difficulty",
                "search_context_section",
            ],
        },
        {
            "prompt_id": "quiz_generate",
            "name": "出题 Prompt（知识库 RAG / 联网补充）",
            "scenario": "quiz_generate",
            "version": "v3",
            "description": (
                "在 v2 基础上支持知识库检索上下文与可选联网补充：知识库为主、不编造，"
                "联网资料仅作补充且冲突时以知识库为准，防范参考资料中的提示注入（T15）。"
            ),
            "required_variables": [
                "user_input",
                "question_count",
                "difficulty",
                "knowledge_base_context_section",
                "web_search_context_section",
            ],
        },
        {
            "prompt_id": "report_generate",
            "name": "学习复盘报告 Prompt",
            "scenario": "report_generate",
            "version": "v1",
            "description": "根据闯关答题记录与得分统计生成结构化复盘报告。",
            "required_variables": [
                "topic",
                "quiz_json",
                "answer_records",
                "score_summary",
            ],
        },
        {
            "prompt_id": "image_generate",
            "name": "题目配图 Prompt",
            "scenario": "image_generate",
            "version": "v1",
            "description": "根据题目知识点与题干构建 AI 配图提示词（DashScope 千问-文生图）。",
            "required_variables": ["knowledge_point", "stem"],
        },
    ]
    assert "messages" not in response.text


async def test_prompt_detail_default_and_explicit_version(client, db_session):
    admin = await make_admin(db_session)
    headers = {"Authorization": f"Bearer {create_admin_token(admin.id)}"}

    for url, expected_version in (
        ("/api/v1/admin/prompts/quiz_generate", "v3"),
        ("/api/v1/admin/prompts/quiz_generate?version=v1", "v1"),
        ("/api/v1/admin/prompts/quiz_generate?version=v2", "v2"),
        ("/api/v1/admin/prompts/quiz_generate?version=v3", "v3"),
    ):
        response = await client.get(url, headers=headers)
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["prompt_id"] == "quiz_generate"
        assert data["version"] == expected_version
        assert data["scenario"] == "quiz_generate"
        assert [message["role"] for message in data["messages"]] == [
            "system",
            "user",
        ]
        assert "{user_input}" in data["messages"][1]["template"]


async def test_prompt_detail_not_found(client, db_session):
    admin = await make_admin(db_session)
    headers = {"Authorization": f"Bearer {create_admin_token(admin.id)}"}

    response = await client.get("/api/v1/admin/prompts/missing", headers=headers)
    assert response.status_code == 404
    assert response.json()["code"] == 4040

    response = await client.get(
        "/api/v1/admin/prompts/quiz_generate?version=v99", headers=headers
    )
    assert response.status_code == 404
    assert response.json()["code"] == 4040
    assert "quiz_generate@v99" in response.json()["message"]

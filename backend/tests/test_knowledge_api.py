"""知识库接口集成测试（真实测试库 + mock 向量化/后台会话工厂）。"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.config import settings
from app.db.models import KbDocument, User
from app.db.session import get_db
from app.main import app
from app.modules.knowledge import repository as knowledge_repository
from app.modules.knowledge import service as knowledge_service
from app.modules.knowledge import vector_store


def make_token(user_id: int, openid: str = "kb-openid") -> str:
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


async def make_user(db_session, openid: str = "kb-openid") -> User:
    user = User(openid=openid)
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest.fixture(autouse=True)
def _use_test_infra(monkeypatch, tmp_path, session_factory):
    monkeypatch.setattr(settings, "kb_upload_dir", str(tmp_path))
    monkeypatch.setattr(knowledge_service, "AsyncSessionLocal", session_factory)


@pytest.fixture
def fake_vector_add(monkeypatch):
    captured: dict = {"chunks": None, "calls": 0}

    async def fake_add(user_id: int, doc_id: str, chunks):
        captured["chunks"] = chunks
        captured["calls"] += 1
        captured["user_id"] = user_id
        captured["doc_id"] = doc_id
        return len(chunks)

    monkeypatch.setattr(vector_store, "add_document_chunks", fake_add)
    return captured


@pytest.fixture
def fake_vector_delete(monkeypatch):
    calls: list[tuple[int, str]] = []

    async def fake_delete(user_id: int, doc_id: str):
        calls.append((user_id, doc_id))
        return 1

    monkeypatch.setattr(vector_store, "delete_document_vectors", fake_delete)
    return calls


@pytest.fixture
async def client(db_session):
    async def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c
    app.dependency_overrides.clear()


async def wait_doc_status(
    client, doc_id: str, token: str, expected: str = "ready", timeout: float = 5.0
) -> dict:
    deadline = time.monotonic() + timeout
    last: dict | None = None
    while time.monotonic() < deadline:
        response = await client.get(
            f"/api/v1/knowledge/documents/{doc_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        last = response.json()["data"]
        if last["status"] == expected:
            return last
        await asyncio.sleep(0.02)
    raise AssertionError(f"文档状态未变为 {expected}：{last}")


async def test_upload_markdown_success_status_ready_and_list(
    client, db_session, fake_vector_add, tmp_path
):
    user = await make_user(db_session)
    token = make_token(user.id)
    content = (
        "# 第一章 Python 基础\n\n"
        "Python 列表推导式可以快速生成列表。\n\n"
        "## 1.1 函数\n\n函数使用 def 定义。"
    ).encode("utf-8")

    response = await client.post(
        "/api/v1/knowledge/documents",
        files={"file": ("python笔记.md", content, "text/markdown")},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 0
    data = body["data"]
    assert data["status"] == "processing"
    assert data["file_name"] == "python笔记.md"
    doc_id = data["doc_id"]
    assert doc_id.startswith("doc_")

    final = await wait_doc_status(client, doc_id, token, "ready")
    assert final["chunk_count"] > 0
    assert fake_vector_add["calls"] == 1
    assert fake_vector_add["user_id"] == user.id
    assert fake_vector_add["doc_id"] == doc_id
    chunks = fake_vector_add["chunks"]
    assert chunks and all("source_label" in c.metadata for c in chunks)

    stored_file = Path(settings.kb_upload_dir) / str(user.id) / f"{doc_id}.md"
    assert stored_file.exists()

    # 列表仅返回未过期文档
    list_resp = await client.get(
        "/api/v1/knowledge/documents",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert list_resp.status_code == 200
    items = list_resp.json()["data"]["items"]
    assert [item["doc_id"] for item in items] == [doc_id]
    assert items[0]["status"] == "ready"
    assert items[0]["chunk_count"] > 0


async def test_upload_validation_errors(client, db_session, monkeypatch):
    user = await make_user(db_session, "validate-openid")
    user_id = user.id
    token = make_token(user_id)
    headers = {"Authorization": f"Bearer {token}"}

    # 不支持的扩展名
    resp = await client.post(
        "/api/v1/knowledge/documents",
        files={"file": ("evil.exe", b"abc", "application/octet-stream")},
        headers=headers,
    )
    assert resp.status_code == 400
    assert resp.json()["code"] == 4001
    assert resp.json()["message"] == (
        "不支持的文件格式：exe，仅支持 PDF/Word/Markdown/文本文件"
    )

    # 无扩展名
    resp = await client.post(
        "/api/v1/knowledge/documents",
        files={"file": ("README", b"abc", "text/plain")},
        headers=headers,
    )
    assert resp.status_code == 400
    assert resp.json()["message"] == (
        "不支持的文件格式：未知，仅支持 PDF/Word/Markdown/文本文件"
    )

    # 空文件
    resp = await client.post(
        "/api/v1/knowledge/documents",
        files={"file": ("empty.txt", b"", "text/plain")},
        headers=headers,
    )
    assert resp.status_code == 400
    assert resp.json()["message"] == "文件内容为空，请重新选择文件"

    # 大小超限
    monkeypatch.setattr(settings, "kb_max_file_size_mb", 1)
    resp = await client.post(
        "/api/v1/knowledge/documents",
        files={"file": ("big.txt", b"a" * (1024 * 1024 + 1), "text/plain")},
        headers=headers,
    )
    assert resp.status_code == 400
    assert resp.json()["message"] == "文件大小超过限制（最大 1MB）"

    # 数量超限
    monkeypatch.setattr(settings, "kb_max_documents_per_user", 1)
    monkeypatch.setattr(settings, "kb_max_file_size_mb", 10)

    async def fake_add(user_id: int, doc_id: str, chunks):
        return len(chunks)

    monkeypatch.setattr(vector_store, "add_document_chunks", fake_add)
    first = await client.post(
        "/api/v1/knowledge/documents",
        files={"file": ("a.txt", "第一份文档".encode(), "text/plain")},
        headers=headers,
    )
    assert first.status_code == 200
    second = await client.post(
        "/api/v1/knowledge/documents",
        files={"file": ("b.txt", "第二份文档".encode(), "text/plain")},
        headers=headers,
    )
    assert second.status_code == 400
    assert second.json()["message"] == (
        "知识库文档数量已达上限（最多 1 篇），请先删除部分文档"
    )

    # 未清理的临时文件不应残留
    user_dir = Path(settings.kb_upload_dir) / str(user_id)
    assert not list(user_dir.glob("*.part")) if user_dir.exists() else True


async def test_knowledge_requires_login_and_tenant_isolation(
    client, db_session, fake_vector_add, fake_vector_delete
):
    resp = await client.post(
        "/api/v1/knowledge/documents",
        files={"file": ("a.txt", "内容".encode(), "text/plain")},
    )
    assert resp.status_code == 401
    assert resp.json()["code"] == 4010

    user_a = await make_user(db_session, "user-a")
    user_b = await make_user(db_session, "user-b")
    token_a = make_token(user_a.id, "user-a")
    token_b = make_token(user_b.id, "user-b")

    upload = await client.post(
        "/api/v1/knowledge/documents",
        files={"file": ("a.txt", "用户A的文档内容".encode(), "text/plain")},
        headers={"Authorization": f"Bearer {token_a}"},
    )
    doc_id = upload.json()["data"]["doc_id"]
    await wait_doc_status(client, doc_id, token_a, "ready")

    # 用户 B 查询/删除均视为不存在
    status_b = await client.get(
        f"/api/v1/knowledge/documents/{doc_id}",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert status_b.status_code == 400
    assert status_b.json()["code"] == 4001
    assert status_b.json()["message"] == "文档不存在或已过期，请重新上传"

    delete_b = await client.delete(
        f"/api/v1/knowledge/documents/{doc_id}",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert delete_b.status_code == 400
    assert delete_b.json()["message"] == "文档不存在"

    # 用户 B 列表看不到用户 A 的文档
    list_b = await client.get(
        "/api/v1/knowledge/documents",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert list_b.json()["data"]["items"] == []
    assert fake_vector_delete == []


async def test_upload_prefers_client_original_file_name(
    client, db_session, fake_vector_add
):
    """小程序临时路径上传时，multipart 文件名可能是随机串；form 字段 file_name 应生效。"""
    user = await make_user(db_session, "filename-openid")
    token = make_token(user.id, "filename-openid")
    content = "# 机器学习基础\n\n监督学习需要标注数据。".encode("utf-8")

    resp = await client.post(
        "/api/v1/knowledge/documents",
        files={
            "file": (
                "QrwDCtu0XMJzf6ea650389e2d5985d55cf249ee69d18.md",
                content,
                "text/markdown",
            )
        },
        data={"file_name": "机器学习笔记.md"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["file_name"] == "机器学习笔记.md"
    doc_id = data["doc_id"]
    final = await wait_doc_status(client, doc_id, token, "ready")
    assert final["file_name"] == "机器学习笔记.md"

    list_resp = await client.get(
        "/api/v1/knowledge/documents",
        headers={"Authorization": f"Bearer {token}"},
    )
    items = list_resp.json()["data"]["items"]
    assert items[0]["file_name"] == "机器学习笔记.md"

    # 路径穿越文件名只保留 basename
    resp2 = await client.post(
        "/api/v1/knowledge/documents",
        files={"file": ("temp.txt", "第二份文档".encode(), "text/plain")},
        data={"file_name": "../../目录/语法笔记.txt"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp2.status_code == 200
    assert resp2.json()["data"]["file_name"] == "语法笔记.txt"


async def test_parse_failure_marks_failed(client, db_session, monkeypatch):
    user = await make_user(db_session, "fail-openid")
    token = make_token(user.id)

    async def fake_add(user_id: int, doc_id: str, chunks):
        return len(chunks)

    monkeypatch.setattr(vector_store, "add_document_chunks", fake_add)
    response = await client.post(
        "/api/v1/knowledge/documents",
        files={"file": ("blank.txt", b"   \n\n", "text/plain")},
        headers={"Authorization": f"Bearer {token}"},
    )
    doc_id = response.json()["data"]["doc_id"]
    final = await wait_doc_status(client, doc_id, token, "failed")
    assert final["error_message"] == "文档解析后未提取到任何内容"
    assert final["chunk_count"] == 0


async def test_delete_document_removes_vectors_file_and_row(
    client, db_session, fake_vector_add, fake_vector_delete
):
    user = await make_user(db_session, "delete-openid")
    token = make_token(user.id)
    response = await client.post(
        "/api/v1/knowledge/documents",
        files={"file": ("del.txt", "待删除文档内容".encode(), "text/plain")},
        headers={"Authorization": f"Bearer {token}"},
    )
    doc_id = response.json()["data"]["doc_id"]
    await wait_doc_status(client, doc_id, token, "ready")
    stored_file = Path(settings.kb_upload_dir) / str(user.id) / f"{doc_id}.txt"
    assert stored_file.exists()

    delete_resp = await client.delete(
        f"/api/v1/knowledge/documents/{doc_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert delete_resp.status_code == 200
    assert delete_resp.json()["code"] == 0
    assert fake_vector_delete == [(user.id, doc_id)]
    assert not stored_file.exists()

    status_resp = await client.get(
        f"/api/v1/knowledge/documents/{doc_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert status_resp.status_code == 400
    rows = (await db_session.execute(select(KbDocument))).scalars().all()
    assert rows == []


async def test_expired_documents_excluded_and_cleanup_removes_assets(
    client, db_session, fake_vector_delete
):
    user = await make_user(db_session, "expire-openid")
    token = make_token(user.id)
    upload_dir = Path(settings.kb_upload_dir) / str(user.id)
    upload_dir.mkdir(parents=True, exist_ok=True)
    file_path = upload_dir / "doc_expired.md"
    file_path.write_text("过期文档内容", encoding="utf-8")

    expired_doc = await knowledge_repository.create_document(
        db_session,
        doc_id="doc_expired",
        user_id=user.id,
        file_name="old.md",
        file_type="md",
        file_size=12,
        file_path=f"{user.id}/doc_expired.md",
        expires_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    assert expired_doc.expires_at is not None
    await db_session.commit()

    list_resp = await client.get(
        "/api/v1/knowledge/documents",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert list_resp.json()["data"]["items"] == []

    status_resp = await client.get(
        "/api/v1/knowledge/documents/doc_expired",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert status_resp.status_code == 400
    assert status_resp.json()["message"] == "文档不存在或已过期，请重新上传"

    cleaned = await knowledge_service.cleanup_expired_documents()
    assert cleaned == 1
    assert fake_vector_delete == [(user.id, "doc_expired")]
    assert not file_path.exists()
    rows = (await db_session.execute(select(KbDocument))).scalars().all()
    assert rows == []


async def test_recover_stale_processing_documents(client, db_session, session_factory):
    user = await make_user(db_session, "stale-openid")
    doc = await knowledge_repository.create_document(
        db_session,
        doc_id="doc_stale",
        user_id=user.id,
        file_name="stale.txt",
        file_type="txt",
        file_size=10,
        file_path=f"{user.id}/doc_stale.txt",
        expires_at=datetime.now(timezone.utc) + timedelta(days=7),
    )
    assert doc.status == "processing"

    count = await knowledge_service.recover_stale_kb_documents()
    assert count >= 1

    refreshed = (
        await db_session.execute(
            select(KbDocument).where(KbDocument.doc_id == "doc_stale")
        )
    ).scalar_one()
    await db_session.refresh(refreshed)
    assert refreshed.status == "failed"
    assert "重新上传" in (refreshed.error_message or "")

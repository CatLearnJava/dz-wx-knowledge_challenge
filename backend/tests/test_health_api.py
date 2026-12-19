"""health 接口 ASGI 集成测试：把 get_db 依赖覆盖到测试库会话。

同时验证 FastAPI 0.168 + httpx ASGITransport 在当前版本栈下端到端可用。
"""

from __future__ import annotations

from httpx import ASGITransport, AsyncClient

from app.db.session import get_db
from app.main import app


async def test_health_returns_ok_with_test_database(db_session) -> None:
    async def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            response = await client.get("/api/v1/health")

        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
    finally:
        app.dependency_overrides.clear()

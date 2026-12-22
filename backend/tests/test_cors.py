"""CORS 中间件测试：预检请求、实际响应与 trace 响应头暴露。"""

from __future__ import annotations

from httpx import ASGITransport, AsyncClient

from app.main import app


async def test_cors_preflight_allows_frontend_origin() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.options(
            "/api/v1/quiz/generate",
            headers={
                "Origin": "http://localhost:10086",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "*"
    assert "POST" in response.headers["access-control-allow-methods"]
    allowed_headers = response.headers["access-control-allow-headers"].lower()
    assert "authorization" in allowed_headers
    assert "content-type" in allowed_headers


async def test_cors_actual_response_exposes_trace_headers() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.get("/", headers={"Origin": "http://localhost:10086"})

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "*"
    exposed = response.headers["access-control-expose-headers"].lower()
    assert "x-trace-id" in exposed
    assert "x-process-time-ms" in exposed
    # trace 中间件仍正常生效
    assert response.headers["x-trace-id"].startswith("trace_")

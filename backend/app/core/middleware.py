"""请求链路中间件：trace_id 注入、请求日志与耗时响应头。

- 前端传入合法 ``x-trace-id`` 时复用，否则生成 ``trace_<12位hex>``；
- 将 trace_id / user_id 写入 ContextVar，日志自动携带；
- 响应统一附带 ``x-trace-id`` 与 ``x-process-time-ms`` 响应头；
- 未捕获异常在中间件内转为统一 500 错误体（带 trace_id），保证响应头始终存在。
"""

from __future__ import annotations

import re
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.responses import Response

from app.common.exceptions import ErrorCode
from app.common.response import ErrorResponse
from app.core.config import settings
from app.core.logging import get_logger
from app.core.request_context import (
    get_trace_id,
    reset_trace_id,
    reset_user_id,
    set_trace_id,
    set_user_id,
)

logger = get_logger(__name__)

_TRACE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")


def _resolve_trace_id(incoming: str | None) -> str:
    if incoming:
        candidate = incoming.strip()
        if _TRACE_ID_PATTERN.fullmatch(candidate):
            return candidate
    return f"trace_{uuid.uuid4().hex[:12]}"


def register_middleware(app: FastAPI) -> None:
    @app.middleware("http")
    async def trace_and_log_middleware(request: Request, call_next):
        start_time = time.perf_counter()

        trace_id = _resolve_trace_id(request.headers.get("x-trace-id"))
        trace_token = set_trace_id(trace_id)
        user_token = set_user_id("-")
        request.state.trace_id = trace_id

        logger.info(
            "request_start method=%s path=%s", request.method, request.url.path
        )

        try:
            try:
                response: Response = await call_next(request)
            except Exception:
                cost_ms = (time.perf_counter() - start_time) * 1000
                logger.exception(
                    "request_exception method=%s path=%s cost_ms=%.2f",
                    request.method,
                    request.url.path,
                    cost_ms,
                )
                response = JSONResponse(
                    status_code=500,
                    content=ErrorResponse(
                        code=int(ErrorCode.INTERNAL_ERROR),
                        message="服务器内部错误，请稍后重试",
                        data=None,
                        trace_id=get_trace_id(),
                    ).model_dump(),
                )

            cost_ms = (time.perf_counter() - start_time) * 1000
            response.headers["x-trace-id"] = trace_id
            response.headers["x-process-time-ms"] = f"{cost_ms:.2f}"

            logger.info(
                "request_end method=%s path=%s status_code=%s cost_ms=%.2f",
                request.method,
                request.url.path,
                response.status_code,
                cost_ms,
            )
            return response
        finally:
            reset_user_id(user_token)
            reset_trace_id(trace_token)


def register_cors(app: FastAPI) -> None:
    """注册 CORS 中间件，处理浏览器 H5 联调与预检请求。

    何时调用：应用启动装配阶段（app.main）调用一次，且放在 trace 中间件之后注册，
    使其位于最外层，异常响应与预检请求也能带上 CORS 响应头。
    """
    origins = [
        origin.strip()
        for origin in settings.cors_allow_origins.split(",")
        if origin.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins or ["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["x-trace-id", "x-process-time-ms"],
        max_age=600,
    )


__all__ = ["register_middleware", "register_cors"]

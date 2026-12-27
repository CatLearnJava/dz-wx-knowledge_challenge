"""统一异常处理：把业务异常、HTTP 异常、参数校验、LLM 错误与未知异常

全部转换为 ``{code, message, data, trace_id}`` 契约响应，并记录结构化日志。
对外文案不暴露上游原始错误、密钥或堆栈细节。
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.common.exceptions import AppError, ErrorCode
from app.common.response import ErrorResponse
from app.core.logging import get_logger
from app.core.request_context import get_trace_id
from app.llm.errors import LLMProviderError

logger = get_logger(__name__)


def map_http_status_to_error_code(status_code: int) -> int:
    """HTTP 状态码 -> 业务错误码映射。"""
    if status_code == 401:
        return int(ErrorCode.UNAUTHORIZED)
    if status_code == 403:
        return int(ErrorCode.FORBIDDEN)
    if status_code == 404:
        return int(ErrorCode.NOT_FOUND)
    if status_code == 405:
        return int(ErrorCode.METHOD_NOT_ALLOWED)
    if status_code == 409:
        return int(ErrorCode.CONFLICT)
    if status_code == 422:
        return int(ErrorCode.VALIDATION_ERROR)
    if status_code == 429:
        return int(ErrorCode.RATE_LIMITED)
    if 400 <= status_code < 500:
        return int(ErrorCode.BAD_REQUEST)
    return int(ErrorCode.INTERNAL_ERROR)


def _error_response(
    *,
    status_code: int,
    code: int,
    message: str,
    data: object | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=ErrorResponse(
            code=code,
            message=message,
            data=data,
            trace_id=get_trace_id(),
        ).model_dump(),
        headers=headers,
    )


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
        logger.warning(
            "app_exception path=%s code=%s message=%s",
            request.url.path,
            exc.code,
            exc.message,
        )
        return _error_response(
            status_code=exc.status_code,
            code=int(exc.code),
            message=exc.message,
            data=exc.data,
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        logger.warning(
            "http_exception path=%s status_code=%s detail=%s",
            request.url.path,
            exc.status_code,
            exc.detail,
        )
        return _error_response(
            status_code=exc.status_code,
            code=map_http_status_to_error_code(exc.status_code),
            message=str(exc.detail),
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = []
        for error in exc.errors():
            loc = ".".join(str(item) for item in error.get("loc", []))
            msg = error.get("msg", "参数错误")
            errors.append({"field": loc, "message": msg})

        logger.warning(
            "validation_exception path=%s errors=%s", request.url.path, errors
        )
        return _error_response(
            status_code=422,
            code=int(ErrorCode.VALIDATION_ERROR),
            message="请求参数校验失败",
            data={"errors": errors},
        )

    @app.exception_handler(LLMProviderError)
    async def llm_provider_error_handler(
        request: Request, exc: LLMProviderError
    ) -> JSONResponse:
        logger.error(
            "llm_provider_error path=%s provider=%s model=%s status_code=%s "
            "message=%s raw_error=%s",
            request.url.path,
            exc.provider,
            exc.model,
            exc.status_code,
            exc.message,
            exc.raw_error,
        )
        return _error_response(
            status_code=500,
            code=int(ErrorCode.LLM_CALL_FAILED),
            message=exc.message,
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        logger.exception(
            "unhandled_exception path=%s error=%r", request.url.path, exc
        )
        return _error_response(
            status_code=500,
            code=int(ErrorCode.INTERNAL_ERROR),
            message="服务器内部错误，请稍后重试",
        )


__all__ = ["register_exception_handlers", "map_http_status_to_error_code"]

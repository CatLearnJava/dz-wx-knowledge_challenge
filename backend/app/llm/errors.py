"""LLM 模型层错误定义与异常归一化。

- ``LLMConfigError``：模型工厂配置错误（继承 ``AppError``，走统一业务异常处理）。
- ``LLMProviderError``：Provider 运行时错误，不直接依赖 FastAPI/HTTP 响应；
  业务层可捕获后再转换为对外业务错误，未捕获时由全局兜底处理器返回安全文案。
  ``raw_error`` 仅用于日志排查，不应原样返回给前端。
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import httpx
from langchain_core.exceptions import OutputParserException
from openai import APIConnectionError, APIStatusError, APITimeoutError
from pydantic import ValidationError

from app.common.exceptions import AppError, ErrorCode
from app.core.logging import get_logger

if TYPE_CHECKING:
    from app.llm.meta import LLMCallMeta

logger = get_logger(__name__)

_MAX_RAW_ERROR_LENGTH = 500


class LLMConfigError(AppError):
    """模型工厂配置错误（未知 provider/model、跨厂商模型、缺少密钥或非法 base_url 等）。"""

    status_code = 500
    code = int(ErrorCode.LLM_CONFIG_ERROR)
    default_message = "模型配置错误"


class LLMProviderError(Exception):
    """LLM 运行时调用错误基类。"""

    default_message = "大模型调用失败"

    def __init__(
        self,
        message: str | None = None,
        *,
        provider: str,
        model: str | None = None,
        status_code: int | None = None,
        raw_error: str | None = None,
        request_id: str | None = None,
        retryable: bool = False,
        call_meta: "LLMCallMeta | None" = None,
        raw_response: str | None = None,
    ) -> None:
        self.message = message if message is not None else self.default_message
        self.provider = provider
        self.model = model
        self.status_code = status_code
        self.raw_error = raw_error
        self.request_id = request_id
        self.retryable = retryable
        # 何时使用：调用失败时由 run_llm_call 尽力附加，供离线评测保留失败现场。
        # call_meta 记录耗时/usage/request_id；raw_response 仅用于显式调试抓取，不进入普通日志。
        self.call_meta = call_meta
        self.raw_response = raw_response
        super().__init__(self.message)


class LLMProviderTimeoutError(LLMProviderError):
    """大模型调用超时（可重试）。"""

    default_message = "大模型调用超时"

    def __init__(self, message: str | None = None, **kwargs) -> None:
        kwargs.setdefault("retryable", True)
        super().__init__(message, **kwargs)


class LLMProviderHTTPError(LLMProviderError):
    """上游返回非 2xx HTTP 状态码（其他未细分状态）。"""

    default_message = "大模型 HTTP 调用失败"


class LLMProviderAuthError(LLMProviderHTTPError):
    """上游认证/鉴权失败（401/403），不可重试。"""

    default_message = "大模型认证失败"


class LLMProviderRateLimitError(LLMProviderHTTPError):
    """上游限流（429），可重试。"""

    default_message = "大模型请求过于频繁"

    def __init__(self, message: str | None = None, **kwargs) -> None:
        kwargs.setdefault("retryable", True)
        super().__init__(message, **kwargs)


class LLMProviderBadRequestError(LLMProviderHTTPError):
    """上游请求参数错误（400），不可重试。"""

    default_message = "大模型请求参数错误"


class LLMProviderConnectionError(LLMProviderError):
    """网络连接或请求失败（可重试）。"""

    default_message = "大模型网络请求失败"

    def __init__(self, message: str | None = None, **kwargs) -> None:
        kwargs.setdefault("retryable", True)
        super().__init__(message, **kwargs)


class LLMProviderResponseParseError(LLMProviderError):
    """响应或结构化输出解析失败（不可重试）。"""

    default_message = "大模型响应解析失败"


def _raw_text(exc: Exception) -> str:
    return str(exc)[:_MAX_RAW_ERROR_LENGTH]


def _extract_request_id(exc: Exception) -> str | None:
    """尽力从上游异常/响应头提取 request_id，便于与服务端日志对齐。"""
    request_id = getattr(exc, "request_id", None)
    if isinstance(request_id, str) and request_id:
        return request_id[:_MAX_RAW_ERROR_LENGTH]

    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if headers is not None:
        for key in ("x-request-id", "request-id"):
            value = headers.get(key)
            if isinstance(value, str) and value:
                return value[:_MAX_RAW_ERROR_LENGTH]
    return None


def _build_http_error(
    status_code: int,
    *,
    provider: str,
    model: str | None,
    raw_error: str,
    request_id: str | None,
) -> LLMProviderHTTPError:
    common = {
        "provider": provider,
        "model": model,
        "status_code": status_code,
        "raw_error": raw_error,
        "request_id": request_id,
    }
    if status_code in (401, 403):
        return LLMProviderAuthError(**common)
    if status_code == 429:
        return LLMProviderRateLimitError(**common)
    if status_code == 400:
        return LLMProviderBadRequestError(**common)
    return LLMProviderHTTPError(retryable=status_code >= 500, **common)


def translate_llm_exception(
    exc: Exception,
    *,
    provider: str,
    model: str | None = None,
) -> LLMProviderError:
    """把 LangChain / OpenAI / httpx 异常归一化为 LLMProviderError。

    已经是 LLMProviderError 的直接透传；返回异常 ``message`` 为安全通用文案，
    ``raw_error`` 仅放排查细节。
    """
    if isinstance(exc, LLMProviderError):
        return exc

    raw = _raw_text(exc)
    request_id = _extract_request_id(exc)

    if isinstance(exc, (APITimeoutError, httpx.TimeoutException, TimeoutError)):
        error: LLMProviderError = LLMProviderTimeoutError(
            provider=provider, model=model, raw_error=raw, request_id=request_id
        )
    elif isinstance(exc, APIStatusError):
        error = _build_http_error(
            exc.status_code,
            provider=provider,
            model=model,
            raw_error=raw,
            request_id=request_id,
        )
    elif isinstance(exc, httpx.HTTPStatusError):
        error = _build_http_error(
            exc.response.status_code,
            provider=provider,
            model=model,
            raw_error=raw,
            request_id=request_id,
        )
    elif isinstance(exc, (APIConnectionError, httpx.RequestError)):
        error = LLMProviderConnectionError(
            provider=provider, model=model, raw_error=raw, request_id=request_id
        )
    elif isinstance(
        exc, (ValidationError, OutputParserException, json.JSONDecodeError)
    ):
        error = LLMProviderResponseParseError(
            provider=provider, model=model, raw_error=raw, request_id=request_id
        )
    else:
        error = LLMProviderError(
            provider=provider, model=model, raw_error=raw, request_id=request_id
        )

    logger.error(
        "LLM 调用异常：provider=%s, model=%s, type=%s, status_code=%s, request_id=%s, error=%s",
        provider,
        model,
        type(exc).__name__,
        error.status_code,
        error.request_id,
        raw,
    )
    return error


__all__ = [
    "LLMConfigError",
    "LLMProviderError",
    "LLMProviderTimeoutError",
    "LLMProviderHTTPError",
    "LLMProviderAuthError",
    "LLMProviderRateLimitError",
    "LLMProviderBadRequestError",
    "LLMProviderConnectionError",
    "LLMProviderResponseParseError",
    "translate_llm_exception",
]

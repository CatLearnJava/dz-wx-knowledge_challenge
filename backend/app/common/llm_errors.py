"""LLM Provider 运行时错误与异常归一化。

Provider 层错误不直接依赖 FastAPI/HTTP 响应；业务层捕获 ``LLMProviderError``
后再转换为对外业务错误（AppError）。``raw_error`` 仅用于日志排查，不应原样返回给前端。
"""

from __future__ import annotations

import json

import httpx
from langchain_core.exceptions import OutputParserException
from openai import APIConnectionError, APIStatusError, APITimeoutError
from pydantic import ValidationError

from app.core.logging import get_logger

logger = get_logger(__name__)

_MAX_RAW_ERROR_LENGTH = 500


class LLMProviderError(Exception):
    """LLM 运行时调用错误基类。"""

    def __init__(
        self,
        message: str,
        *,
        provider: str,
        status_code: int | None = None,
        raw_error: str | None = None,
    ) -> None:
        self.message = message
        self.provider = provider
        self.status_code = status_code
        self.raw_error = raw_error
        super().__init__(message)


class LLMProviderTimeoutError(LLMProviderError):
    """大模型调用超时。"""


class LLMProviderHTTPError(LLMProviderError):
    """上游返回非 2xx HTTP 状态码。"""


class LLMProviderConnectionError(LLMProviderError):
    """网络连接或请求失败。"""


class LLMProviderResponseParseError(LLMProviderError):
    """响应或结构化输出解析失败。"""


def _raw_text(exc: Exception) -> str:
    return str(exc)[:_MAX_RAW_ERROR_LENGTH]


def translate_llm_exception(exc: Exception, *, provider: str) -> LLMProviderError:
    """把 LangChain / OpenAI / httpx 异常归一化为 LLMProviderError。

    已经是 LLMProviderError 的直接透传；返回异常 ``message`` 为安全通用文案，
    ``raw_error`` 仅放排查细节。
    """
    if isinstance(exc, LLMProviderError):
        return exc

    raw = _raw_text(exc)

    if isinstance(exc, (APITimeoutError, httpx.TimeoutException)):
        error: LLMProviderError = LLMProviderTimeoutError(
            "大模型调用超时", provider=provider, raw_error=raw
        )
    elif isinstance(exc, APIStatusError):
        error = LLMProviderHTTPError(
            "大模型 HTTP 调用失败",
            provider=provider,
            status_code=exc.status_code,
            raw_error=raw,
        )
    elif isinstance(exc, httpx.HTTPStatusError):
        error = LLMProviderHTTPError(
            "大模型 HTTP 调用失败",
            provider=provider,
            status_code=exc.response.status_code,
            raw_error=raw,
        )
    elif isinstance(exc, (APIConnectionError, httpx.RequestError)):
        error = LLMProviderConnectionError(
            "大模型网络请求失败", provider=provider, raw_error=raw
        )
    elif isinstance(
        exc, (ValidationError, OutputParserException, json.JSONDecodeError)
    ):
        error = LLMProviderResponseParseError(
            "大模型响应解析失败", provider=provider, raw_error=raw
        )
    else:
        error = LLMProviderError("大模型调用失败", provider=provider, raw_error=raw)

    logger.error(
        "LLM 调用异常：provider=%s, type=%s, status_code=%s, error=%s",
        provider,
        type(exc).__name__,
        error.status_code,
        raw,
    )
    return error


__all__ = [
    "LLMProviderError",
    "LLMProviderTimeoutError",
    "LLMProviderHTTPError",
    "LLMProviderConnectionError",
    "LLMProviderResponseParseError",
    "translate_llm_exception",
]

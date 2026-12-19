"""LLM Provider 运行时错误归一化单测。"""

from __future__ import annotations

import json

import httpx
import pytest
from langchain_core.exceptions import OutputParserException
from openai import APIConnectionError, APIStatusError, APITimeoutError
from pydantic import BaseModel, ValidationError

from app.llm.errors import (
    LLMProviderAuthError,
    LLMProviderBadRequestError,
    LLMProviderConnectionError,
    LLMProviderError,
    LLMProviderHTTPError,
    LLMProviderRateLimitError,
    LLMProviderResponseParseError,
    LLMProviderTimeoutError,
    translate_llm_exception,
)


def make_request() -> httpx.Request:
    return httpx.Request("POST", "https://example.com/chat/completions")


def make_status_error(status_code: int, headers: dict | None = None) -> APIStatusError:
    response = httpx.Response(
        status_code, request=make_request(), headers=headers or {}
    )
    return APIStatusError("rate limited details", response=response, body=None)


def test_httpx_timeout_mapped():
    exc = httpx.ReadTimeout("read timeout", request=make_request())
    error = translate_llm_exception(exc, provider="deepseek", model="deepseek-chat")
    assert type(error) is LLMProviderTimeoutError
    assert error.provider == "deepseek"
    assert error.model == "deepseek-chat"
    assert error.message == "大模型调用超时"
    assert error.status_code is None
    assert error.raw_error == "read timeout"
    assert error.retryable is True


def test_openai_timeout_mapped():
    exc = APITimeoutError(request=make_request())
    error = translate_llm_exception(exc, provider="qwen")
    assert isinstance(error, LLMProviderTimeoutError)


def test_builtin_timeout_error_mapped():
    error = translate_llm_exception(TimeoutError("timed out"), provider="deepseek")
    assert type(error) is LLMProviderTimeoutError
    assert error.message == "大模型调用超时"


def test_openai_api_status_rate_limit_mapped():
    exc = make_status_error(429, headers={"x-request-id": "req-429"})

    error = translate_llm_exception(exc, provider="deepseek")

    assert type(error) is LLMProviderRateLimitError
    assert isinstance(error, LLMProviderHTTPError)
    assert error.status_code == 429
    assert error.message == "大模型请求过于频繁"
    assert error.retryable is True
    assert error.request_id == "req-429"
    # 通用文案不暴露上游原始错误细节
    assert "rate limited details" not in str(error)
    assert "rate limited details" in (error.raw_error or "")


@pytest.mark.parametrize("status_code", [401, 403])
def test_openai_api_status_auth_mapped(status_code):
    error = translate_llm_exception(
        make_status_error(status_code), provider="deepseek"
    )
    assert type(error) is LLMProviderAuthError
    assert error.status_code == status_code
    assert error.message == "大模型认证失败"
    assert error.retryable is False


def test_openai_api_status_bad_request_mapped():
    error = translate_llm_exception(make_status_error(400), provider="qwen")
    assert type(error) is LLMProviderBadRequestError
    assert error.status_code == 400
    assert error.message == "大模型请求参数错误"
    assert error.retryable is False


def test_httpx_http_status_error_mapped():
    response = httpx.Response(502, request=make_request())
    exc = httpx.HTTPStatusError("bad gateway", request=make_request(), response=response)

    error = translate_llm_exception(exc, provider="qwen")

    assert type(error) is LLMProviderHTTPError
    assert error.status_code == 502
    assert error.message == "大模型 HTTP 调用失败"
    assert error.retryable is True


def test_openai_connection_error_mapped():
    exc = APIConnectionError(request=make_request())
    error = translate_llm_exception(exc, provider="deepseek")
    assert type(error) is LLMProviderConnectionError
    assert error.message == "大模型网络请求失败"
    assert error.retryable is True


def test_httpx_request_error_mapped():
    exc = httpx.ConnectError("connection refused", request=make_request())
    error = translate_llm_exception(exc, provider="qwen")
    assert type(error) is LLMProviderConnectionError


def test_pydantic_validation_error_mapped():
    class Sample(BaseModel):
        value: int

    with pytest.raises(ValidationError) as exc_info:
        Sample(value="not-int")

    error = translate_llm_exception(exc_info.value, provider="deepseek")
    assert type(error) is LLMProviderResponseParseError
    assert error.message == "大模型响应解析失败"
    assert error.retryable is False


def test_output_parser_error_mapped():
    exc = OutputParserException("bad output")
    error = translate_llm_exception(exc, provider="qwen")
    assert type(error) is LLMProviderResponseParseError


def test_json_decode_error_mapped():
    exc = json.JSONDecodeError("bad json", "doc", 0)
    error = translate_llm_exception(exc, provider="deepseek")
    assert type(error) is LLMProviderResponseParseError


def test_unknown_error_mapped_to_base():
    exc = RuntimeError("unexpected boom")
    error = translate_llm_exception(exc, provider="deepseek")
    assert type(error) is LLMProviderError
    assert error.message == "大模型调用失败"
    assert error.raw_error == "unexpected boom"


def test_existing_llm_provider_error_passthrough():
    original = LLMProviderTimeoutError(provider="deepseek", model="deepseek-chat")
    error = translate_llm_exception(original, provider="qwen", model="qwen-plus")
    assert error is original

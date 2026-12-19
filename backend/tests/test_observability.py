"""可观测性与兜底机制单测：请求上下文、日志注入、中间件、统一异常处理、LLM 调用包装与元数据。"""

from __future__ import annotations

import logging
import re

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import AIMessage
from pydantic import BaseModel, Field

from app.common.exceptions import ContentFilterError
from app.core import logging as core_logging
from app.core.exception_handlers import (
    map_http_status_to_error_code,
    register_exception_handlers,
)
from app.core.logging import RequestContextFilter, setup_logging
from app.core.middleware import register_middleware
from app.core.request_context import (
    get_trace_id,
    get_user_id,
    reset_trace_id,
    reset_user_id,
    set_trace_id,
    set_user_id,
)
from app.llm import (
    LLMProviderAuthError,
    LLMProviderError,
    LLMProviderResponseParseError,
    LLMProviderTimeoutError,
    build_call_meta,
    extract_finish_reason,
    extract_usage,
    run_llm_call,
)

TRACE_ID_RE = re.compile(r"^trace_[0-9a-f]{12}$")


# ---------------------------------------------------------------------------
# request_context 与日志注入
# ---------------------------------------------------------------------------


def test_request_context_set_get_reset():
    trace_token = set_trace_id("trace_abc")
    user_token = set_user_id("42")
    try:
        assert get_trace_id() == "trace_abc"
        assert get_user_id() == "42"
    finally:
        reset_user_id(user_token)
        reset_trace_id(trace_token)

    assert get_trace_id() == "-"
    assert get_user_id() == "-"


def test_request_context_filter_injects_trace_and_user():
    record = logging.LogRecord(
        "app.test", logging.INFO, __file__, 1, "hello", None, None
    )
    trace_token = set_trace_id("trace_abc")
    user_token = set_user_id("42")
    try:
        assert RequestContextFilter().filter(record) is True
        assert record.trace_id == "trace_abc"
        assert record.user_id == "42"

        formatter = core_logging.PlainLogFormatter(
            fmt=core_logging._PLAIN_FORMAT, datefmt=core_logging._DATE_FORMAT
        )
        text = formatter.format(record)
    finally:
        reset_user_id(user_token)
        reset_trace_id(trace_token)

    assert "trace_id=trace_abc" in text
    assert "user_id=42" in text
    assert "hello" in text


def test_request_context_filter_defaults_to_dash():
    record = logging.LogRecord(
        "app.test", logging.INFO, __file__, 1, "no context", None, None
    )
    assert RequestContextFilter().filter(record) is True
    assert record.trace_id == "-"
    assert record.user_id == "-"


def test_setup_logging_installs_request_context_filter():
    app_logger = setup_logging()
    assert app_logger.handlers
    handler = app_logger.handlers[0]
    assert any(isinstance(f, RequestContextFilter) for f in handler.filters)


# ---------------------------------------------------------------------------
# 中间件与统一异常处理（独立测试 app，不依赖数据库）
# ---------------------------------------------------------------------------


class _Payload(BaseModel):
    count: int = Field(ge=1)


def _build_app() -> FastAPI:
    test_app = FastAPI()
    register_middleware(test_app)
    register_exception_handlers(test_app)

    @test_app.get("/ok")
    async def ok():
        return {"ok": True}

    @test_app.get("/app-error")
    async def app_error():
        raise ContentFilterError("bad content", data={"reason": "keyword"})

    @test_app.get("/llm-error")
    async def llm_error():
        raise LLMProviderError(
            "大模型调用超时",
            provider="deepseek",
            model="deepseek-chat",
            status_code=504,
            raw_error="upstream secret detail",
        )

    @test_app.get("/boom")
    async def boom():
        raise RuntimeError("db password leaked")

    @test_app.post("/validate")
    async def validate(payload: _Payload):
        return {"count": payload.count}

    return test_app


async def _request(method: str, path: str, **kwargs):
    test_app = _build_app()
    transport = ASGITransport(app=test_app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        return await client.request(method, path, **kwargs)


def _assert_error_envelope(
    response, *, status_code: int, code: int, message: str, data=None
) -> str:
    assert response.status_code == status_code
    trace_id = response.headers.get("x-trace-id")
    assert trace_id
    assert response.headers.get("x-process-time-ms") is not None
    assert response.json() == {
        "code": code,
        "message": message,
        "data": data,
        "trace_id": trace_id,
    }
    return trace_id


async def test_middleware_generates_trace_id_and_headers():
    response = await _request("GET", "/ok")

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert TRACE_ID_RE.fullmatch(response.headers["x-trace-id"])
    float(response.headers["x-process-time-ms"])
    # 请求结束后上下文已复位
    assert get_trace_id() == "-"


async def test_middleware_reuses_valid_client_trace_id():
    response = await _request(
        "GET", "/ok", headers={"x-trace-id": "trace_client123"}
    )
    assert response.headers["x-trace-id"] == "trace_client123"


async def test_middleware_replaces_invalid_client_trace_id():
    response = await _request(
        "GET", "/ok", headers={"x-trace-id": "invalid trace id !"}
    )
    trace_id = response.headers["x-trace-id"]
    assert trace_id != "invalid trace id !"
    assert TRACE_ID_RE.fullmatch(trace_id)


async def test_app_error_handler_returns_unified_error_with_data():
    response = await _request("GET", "/app-error")
    _assert_error_envelope(
        response,
        status_code=400,
        code=4000,
        message="bad content",
        data={"reason": "keyword"},
    )


async def test_llm_provider_error_handler_hides_raw_error():
    response = await _request("GET", "/llm-error")
    _assert_error_envelope(
        response,
        status_code=500,
        code=5002,
        message="大模型调用超时",
    )
    assert "upstream secret detail" not in response.text


async def test_unhandled_exception_returns_unified_500_with_trace_id():
    response = await _request("GET", "/boom")
    _assert_error_envelope(
        response,
        status_code=500,
        code=5000,
        message="服务器内部错误，请稍后重试",
    )
    assert "db password leaked" not in response.text


async def test_validation_error_returns_422_with_field_errors():
    response = await _request("POST", "/validate", json={"count": 0})
    trace_id = _assert_error_envelope(
        response,
        status_code=422,
        code=4220,
        message="请求参数校验失败",
        data=response.json()["data"],
    )
    assert response.json()["trace_id"] == trace_id
    errors = response.json()["data"]["errors"]
    assert errors and any("count" in item["field"] for item in errors)
    assert all(item["message"] for item in errors)


async def test_unknown_path_returns_404_mapped_code():
    response = await _request("GET", "/not-exists")
    _assert_error_envelope(
        response,
        status_code=404,
        code=4040,
        message="Not Found",
    )


async def test_method_not_allowed_returns_405_mapped_code():
    response = await _request("POST", "/ok")
    assert response.status_code == 405
    body = response.json()
    assert body["code"] == 4050
    assert body["trace_id"] == response.headers["x-trace-id"]


@pytest.mark.parametrize(
    "status_code,expected",
    [
        (401, 4010),
        (403, 4030),
        (404, 4040),
        (405, 4050),
        (422, 4220),
        (400, 4000),
        (418, 4000),
        (500, 5000),
        (503, 5000),
    ],
)
def test_map_http_status_to_error_code(status_code, expected):
    assert map_http_status_to_error_code(status_code) == expected


# ---------------------------------------------------------------------------
# LLM 调用元数据（usage / finish_reason / meta）
# ---------------------------------------------------------------------------


def test_extract_usage_prefers_usage_metadata():
    message = AIMessage(
        content="hi",
        usage_metadata={
            "input_tokens": 10,
            "output_tokens": 5,
            "total_tokens": 15,
            "input_token_details": {"cache_read": 3},
        },
    )
    usage = extract_usage(message)
    assert usage is not None
    assert usage.prompt_tokens == 10
    assert usage.completion_tokens == 5
    assert usage.total_tokens == 15
    assert usage.cached_tokens == 3


def test_extract_usage_falls_back_to_token_usage_and_keeps_zero():
    message = AIMessage(
        content="hi",
        response_metadata={
            "token_usage": {
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
                "prompt_tokens_details": {"cached_tokens": 4},
            }
        },
    )
    usage = extract_usage(message)
    assert usage is not None
    assert usage.prompt_tokens == 0
    assert usage.completion_tokens == 0
    assert usage.total_tokens == 0
    assert usage.cached_tokens == 4


def test_extract_usage_returns_none_when_absent():
    assert extract_usage(AIMessage(content="hi")) is None
    assert extract_usage(None) is None


def test_extract_finish_reason_and_build_copy():
    message = AIMessage(
        content="hi",
        response_metadata={"finish_reason": "stop", "request_id": "req-1"},
    )
    assert extract_finish_reason(message) == "stop"
    meta = build_call_meta(
        provider="deepseek",
        model="deepseek-chat",
        latency_ms=12.345,
        temperature=0.4,
        max_tokens=1024,
        message=message,
    )
    assert meta.provider == "deepseek"
    assert meta.model == "deepseek-chat"
    assert meta.latency_ms == 12.35
    assert meta.temperature == 0.4
    assert meta.max_tokens == 1024
    assert meta.finish_reason == "stop"
    assert meta.request_id == "req-1"
    assert meta.usage is None


# ---------------------------------------------------------------------------
# run_llm_call 统一调用包装
# ---------------------------------------------------------------------------


class _RecordingLogger:
    def __init__(self) -> None:
        self.infos: list[str] = []
        self.errors: list[str] = []

    def info(self, msg, *args):
        self.infos.append(msg % args if args else msg)

    def error(self, msg, *args):
        self.errors.append(msg % args if args else msg)


async def test_run_llm_call_returns_data_meta_and_safe_log():
    recorder = _RecordingLogger()
    message = AIMessage(
        content="TOP SECRET PROMPT ECHO",
        usage_metadata={"input_tokens": 6, "output_tokens": 3, "total_tokens": 9},
        response_metadata={"finish_reason": "stop", "request_id": "req-9"},
    )

    async def fake_call():
        return message

    result = await run_llm_call(
        provider="deepseek",
        model="deepseek-chat",
        call=fake_call,
        temperature=0.4,
        max_tokens=512,
        logger=recorder,
        operation="unit_test",
    )

    assert result.data is message
    assert result.meta.provider == "deepseek"
    assert result.meta.model == "deepseek-chat"
    assert result.meta.usage is not None
    assert result.meta.usage.total_tokens == 9
    assert result.meta.finish_reason == "stop"
    assert result.meta.request_id == "req-9"
    assert result.meta.max_tokens == 512
    assert result.meta.latency_ms >= 0
    assert len(recorder.infos) == 1
    assert "operation=unit_test" in recorder.infos[0]
    assert "provider=deepseek" in recorder.infos[0]
    assert "TOP SECRET PROMPT ECHO" not in recorder.infos[0]


async def test_run_llm_call_unwraps_include_raw_result():
    recorder = _RecordingLogger()
    raw = AIMessage(
        content="raw",
        usage_metadata={"input_tokens": 1, "output_tokens": 2, "total_tokens": 3},
        response_metadata={"finish_reason": "tool_calls"},
    )
    parsed = {"questions": []}

    async def fake_call():
        return {"raw": raw, "parsed": parsed, "parsing_error": None}

    result = await run_llm_call(
        provider="qwen",
        model="qwen-plus",
        call=fake_call,
        logger=recorder,
    )
    assert result.data is parsed
    assert result.meta.usage.total_tokens == 3
    assert result.meta.finish_reason == "tool_calls"


async def test_run_llm_call_raises_parse_error_on_parsing_error():
    recorder = _RecordingLogger()

    async def fake_call():
        return {
            "raw": AIMessage(content="not json"),
            "parsed": None,
            "parsing_error": OutputParserException("bad output"),
        }

    with pytest.raises(LLMProviderResponseParseError) as exc_info:
        await run_llm_call(
            provider="deepseek",
            model="deepseek-chat",
            call=fake_call,
            logger=recorder,
            operation="parse_fail",
        )

    assert exc_info.value.provider == "deepseek"
    assert exc_info.value.model == "deepseek-chat"
    assert recorder.errors and "parse_fail" in recorder.errors[0]


async def test_run_llm_call_raises_parse_error_when_parsed_missing():
    async def fake_call():
        return {"raw": AIMessage(content="x"), "parsed": None, "parsing_error": None}

    with pytest.raises(LLMProviderResponseParseError):
        await run_llm_call(provider="deepseek", call=fake_call)


async def test_run_llm_call_translates_timeout_and_logs_safely():
    recorder = _RecordingLogger()

    async def fake_call():
        raise httpx.ReadTimeout(
            "read timeout detail", request=httpx.Request("POST", "https://example.com")
        )

    with pytest.raises(LLMProviderTimeoutError) as exc_info:
        await run_llm_call(
            provider="deepseek",
            model="deepseek-chat",
            call=fake_call,
            logger=recorder,
            operation="timeout_case",
        )

    error = exc_info.value
    assert error.message == "大模型调用超时"
    assert error.raw_error == "read timeout detail"
    assert recorder.errors
    assert "timeout_case" in recorder.errors[0]
    assert "read timeout detail" not in recorder.errors[0]


async def test_run_llm_call_passthrough_existing_provider_error():
    original = LLMProviderAuthError(
        provider="deepseek", status_code=401, raw_error="bad key"
    )

    async def fake_call():
        raise original

    with pytest.raises(LLMProviderError) as exc_info:
        await run_llm_call(provider="deepseek", call=fake_call)

    assert exc_info.value is original

"""统一的 LLM 调用包装：耗时统计、异常归一化、结构化输出解包与可观测日志。

调用方只需传入一个无参协程 ``call``，其余（异常翻译、meta 提取、日志）由本模块负责；
日志只记录安全指标（provider/model/耗时/usage/finish_reason/request_id），不记录 prompt 与响应正文。
"""

from __future__ import annotations

import json
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from app.core.logging import get_logger
from app.llm.errors import (
    LLMProviderError,
    LLMProviderResponseParseError,
    translate_llm_exception,
)
from app.llm.meta import LLMCallMeta, build_call_meta

_default_logger = get_logger(__name__)

_RAW_RESULT_KEYS = frozenset({"raw", "parsed", "parsing_error"})
# 失败调试原始响应最大保留字符数；仅显式开启评测抓取时写入独立调试文件，不进入普通日志/报告
_MAX_RAW_RESPONSE_CAPTURE_LENGTH = 5000


def _serialize_raw_response_for_debug(raw_message: Any) -> str | None:
    """把模型原始响应转换为截断后的可读文本，供失败时显式调试抓取。

    何时调用：解析失败/结果为空的异常路径中，由 run_llm_call 附加到异常对象；
    不用于正常成功日志，避免记录完整模型正文。
    """
    if raw_message is None:
        return None
    content = getattr(raw_message, "content", None)
    tool_calls = getattr(raw_message, "tool_calls", None)
    if content is not None or tool_calls is not None:
        payload: Any = {"content": content, "tool_calls": tool_calls}
    elif isinstance(raw_message, (dict, list, str)):
        payload = raw_message
    else:
        payload = str(raw_message)
    try:
        text = json.dumps(payload, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        text = str(payload)
    return text[:_MAX_RAW_RESPONSE_CAPTURE_LENGTH]


@dataclass
class LLMCallResult:
    """LLM 调用结果：业务数据 + 可观测元数据。"""

    data: Any
    meta: LLMCallMeta


def _raw_text(exc: Exception) -> str:
    return str(exc)[:500]


def _translate_parsing_error(
    exc: Exception, *, provider: str, model: str | None
) -> LLMProviderError:
    translated = translate_llm_exception(exc, provider=provider, model=model)
    if isinstance(translated, LLMProviderResponseParseError):
        return translated
    return LLMProviderResponseParseError(
        provider=provider, model=model, raw_error=_raw_text(exc)
    )


async def run_llm_call(
    *,
    provider: str,
    model: str | None = None,
    call: Callable[[], Awaitable[Any]],
    temperature: float | None = None,
    max_tokens: int | None = None,
    logger: Any = None,
    operation: str | None = None,
    prompt_id: str | None = None,
    prompt_version: str | None = None,
    scenario: str | None = None,
) -> LLMCallResult:
    """执行一次 LLM 调用并返回 ``LLMCallResult``。

    - 支持 ``with_structured_output(..., include_raw=True)`` 返回的
      ``{"raw", "parsed", "parsing_error"}`` 字典：解析失败转
      ``LLMProviderResponseParseError``，成功时 ``data`` 为 ``parsed``。
    - 任何异常统一经 ``translate_llm_exception`` 转成 ``LLMProviderError``。
    """
    log = logger or _default_logger
    start = time.perf_counter()
    try:
        raw_result = await call()
    except Exception as exc:
        latency_ms = (time.perf_counter() - start) * 1000
        error = translate_llm_exception(exc, provider=provider, model=model)
        # 何时调用：调用阶段直接抛异常时，仍构造最小调用元数据（耗时可用，usage 可能缺失）
        # 并附加到异常，供离线评测保留失败耗时；不记录响应正文。
        error.call_meta = build_call_meta(
            provider=provider,
            model=model,
            latency_ms=latency_ms,
            temperature=temperature,
            max_tokens=max_tokens,
            prompt_id=prompt_id,
            prompt_version=prompt_version,
            scenario=scenario,
            message=None,
        )
        if getattr(error, "raw_response", None) is None:
            error.raw_response = _serialize_raw_response_for_debug(
                getattr(exc, "llm_output", None)
            )
        log.error(
            "LLM 调用失败：operation=%s prompt=%s@%s scenario=%s provider=%s "
            "model=%s latency_ms=%.2f error_type=%s status_code=%s retryable=%s "
            "message=%s",
            operation or "-",
            prompt_id or "-",
            prompt_version or "-",
            scenario or "-",
            provider,
            model,
            latency_ms,
            type(error).__name__,
            error.status_code,
            error.retryable,
            error.message,
        )
        if error is exc:
            raise
        raise error from exc

    latency_ms = (time.perf_counter() - start) * 1000
    raw_message = raw_result
    data = raw_result

    if isinstance(raw_result, dict) and _RAW_RESULT_KEYS.issubset(raw_result.keys()):
        raw_message = raw_result.get("raw")
        parsing_error = raw_result.get("parsing_error")
        if parsing_error is not None:
            # 何时调用：include_raw 返回 parsing_error 时，先用原始响应构建元数据，
            # 附加到异常后再抛出，使评测失败记录仍保留耗时、token、request_id 与 raw_error。
            meta = build_call_meta(
                provider=provider,
                model=model,
                latency_ms=latency_ms,
                temperature=temperature,
                max_tokens=max_tokens,
                prompt_id=prompt_id,
                prompt_version=prompt_version,
                scenario=scenario,
                message=raw_message,
            )
            error = _translate_parsing_error(
                parsing_error, provider=provider, model=model
            )
            error.call_meta = meta
            error.request_id = error.request_id or meta.request_id
            error.raw_response = _serialize_raw_response_for_debug(raw_message)
            log.error(
                "LLM 结构化输出解析失败：operation=%s prompt=%s@%s scenario=%s "
                "provider=%s model=%s latency_ms=%.2f request_id=%s message=%s",
                operation or "-",
                prompt_id or "-",
                prompt_version or "-",
                scenario or "-",
                provider,
                model,
                latency_ms,
                meta.request_id,
                error.message,
            )
            raise error from parsing_error
        data = raw_result.get("parsed")
        if data is None:
            meta = build_call_meta(
                provider=provider,
                model=model,
                latency_ms=latency_ms,
                temperature=temperature,
                max_tokens=max_tokens,
                prompt_id=prompt_id,
                prompt_version=prompt_version,
                scenario=scenario,
                message=raw_message,
            )
            error = LLMProviderResponseParseError(
                provider=provider,
                model=model,
                raw_error="大模型未返回可解析的结构化结果",
                request_id=meta.request_id,
                call_meta=meta,
                raw_response=_serialize_raw_response_for_debug(raw_message),
            )
            log.error(
                "LLM 结构化输出为空：operation=%s prompt=%s@%s scenario=%s "
                "provider=%s model=%s latency_ms=%.2f request_id=%s",
                operation or "-",
                prompt_id or "-",
                prompt_version or "-",
                scenario or "-",
                provider,
                model,
                latency_ms,
                meta.request_id,
            )
            raise error

    meta = build_call_meta(
        provider=provider,
        model=model,
        latency_ms=latency_ms,
        temperature=temperature,
        max_tokens=max_tokens,
        prompt_id=prompt_id,
        prompt_version=prompt_version,
        scenario=scenario,
        message=raw_message,
    )
    log.info(
        "LLM 调用完成：operation=%s prompt=%s@%s scenario=%s provider=%s "
        "model=%s latency_ms=%s finish_reason=%s request_id=%s usage=%s",
        operation or "-",
        meta.prompt_id or "-",
        meta.prompt_version or "-",
        meta.scenario or "-",
        meta.provider,
        meta.model,
        meta.latency_ms,
        meta.finish_reason,
        meta.request_id,
        meta.usage.model_dump() if meta.usage is not None else None,
    )
    return LLMCallResult(data=data, meta=meta)


__all__ = ["LLMCallResult", "run_llm_call"]

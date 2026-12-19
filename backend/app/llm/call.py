"""统一的 LLM 调用包装：耗时统计、异常归一化、结构化输出解包与可观测日志。

调用方只需传入一个无参协程 ``call``，其余（异常翻译、meta 提取、日志）由本模块负责；
日志只记录安全指标（provider/model/耗时/usage/finish_reason/request_id），不记录 prompt 与响应正文。
"""

from __future__ import annotations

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
        log.error(
            "LLM 调用失败：operation=%s provider=%s model=%s latency_ms=%.2f "
            "error_type=%s status_code=%s retryable=%s message=%s",
            operation or "-",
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
            error = _translate_parsing_error(
                parsing_error, provider=provider, model=model
            )
            log.error(
                "LLM 结构化输出解析失败：operation=%s provider=%s model=%s "
                "latency_ms=%.2f message=%s",
                operation or "-",
                provider,
                model,
                latency_ms,
                error.message,
            )
            raise error from parsing_error
        data = raw_result.get("parsed")
        if data is None:
            error = LLMProviderResponseParseError(
                provider=provider,
                model=model,
                raw_error="大模型未返回可解析的结构化结果",
            )
            log.error(
                "LLM 结构化输出为空：operation=%s provider=%s model=%s latency_ms=%.2f",
                operation or "-",
                provider,
                model,
                latency_ms,
            )
            raise error

    meta = build_call_meta(
        provider=provider,
        model=model,
        latency_ms=latency_ms,
        temperature=temperature,
        max_tokens=max_tokens,
        message=raw_message,
    )
    log.info(
        "LLM 调用完成：operation=%s provider=%s model=%s latency_ms=%s "
        "finish_reason=%s request_id=%s usage=%s",
        operation or "-",
        meta.provider,
        meta.model,
        meta.latency_ms,
        meta.finish_reason,
        meta.request_id,
        meta.usage.model_dump() if meta.usage is not None else None,
    )
    return LLMCallResult(data=data, meta=meta)


__all__ = ["LLMCallResult", "run_llm_call"]

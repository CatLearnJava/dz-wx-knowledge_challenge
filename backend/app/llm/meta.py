"""LLM 调用元数据：用量（usage）与调用摘要（meta）。

只抽取可安全记录的指标（token 用量、耗时、finish_reason、上游 request_id），
不包含 prompt/响应正文，避免敏感信息进入日志。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, Field


class LLMUsage(BaseModel):
    """单次模型调用的 token 用量（上游未返回时保持 None）。"""

    prompt_tokens: int | None = Field(default=None, description="输入 token 数")
    completion_tokens: int | None = Field(default=None, description="输出 token 数")
    total_tokens: int | None = Field(default=None, description="总 token 数")
    cached_tokens: int | None = Field(default=None, description="命中缓存的输入 token 数")


class LLMCallMeta(BaseModel):
    """单次模型调用的可观测摘要（用于结构化日志与后续用量统计）。"""

    provider: str
    model: str | None = Field(default=None, description="实际调用的模型名")
    latency_ms: float = Field(description="调用耗时（毫秒）")
    temperature: float | None = Field(default=None, description="调用 temperature")
    max_tokens: int | None = Field(default=None, description="调用 max_tokens")
    prompt_id: str | None = Field(default=None, description="使用的 Prompt ID")
    prompt_version: str | None = Field(default=None, description="使用的 Prompt 版本")
    scenario: str | None = Field(default=None, description="Prompt 业务场景")
    finish_reason: str | None = Field(default=None, description="结束原因")
    request_id: str | None = Field(default=None, description="上游请求 ID")
    usage: LLMUsage | None = Field(default=None, description="token 用量")


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _mapping_get(container: Any, key: str) -> Any:
    if isinstance(container, Mapping):
        return container.get(key)
    return getattr(container, key, None)


def _first_not_none(container: Any, *keys: str) -> Any:
    for key in keys:
        value = _mapping_get(container, key)
        if value is not None:
            return value
    return None


def _usage_from_mapping(raw: Any) -> LLMUsage | None:
    if raw is None:
        return None

    prompt_tokens = _as_int(_first_not_none(raw, "prompt_tokens", "input_tokens"))
    completion_tokens = _as_int(
        _first_not_none(raw, "completion_tokens", "output_tokens")
    )
    total_tokens = _as_int(_mapping_get(raw, "total_tokens"))

    cached_tokens: int | None = None
    prompt_details = _mapping_get(raw, "prompt_tokens_details")
    if prompt_details is not None:
        cached_tokens = _as_int(_mapping_get(prompt_details, "cached_tokens"))
    if cached_tokens is None:
        input_details = _mapping_get(raw, "input_token_details")
        if input_details is not None:
            cached_tokens = _as_int(
                _first_not_none(input_details, "cache_read", "cached_tokens")
            )

    if (
        prompt_tokens is None
        and completion_tokens is None
        and total_tokens is None
        and cached_tokens is None
    ):
        return None

    return LLMUsage(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        cached_tokens=cached_tokens,
    )


def extract_usage(message: Any) -> LLMUsage | None:
    """从 LangChain AIMessage 风格的响应中提取 usage。

    优先读取 ``usage_metadata``（归一化字段），缺失时回退
    ``response_metadata.token_usage`` / ``response_metadata.usage``。
    """
    if message is None:
        return None

    usage_metadata = getattr(message, "usage_metadata", None)
    if usage_metadata is None and isinstance(message, Mapping):
        usage_metadata = message.get("usage_metadata")
    if usage_metadata:
        usage = _usage_from_mapping(usage_metadata)
        if usage is not None:
            return usage

    response_metadata = getattr(message, "response_metadata", None)
    if response_metadata is None and isinstance(message, Mapping):
        response_metadata = message.get("response_metadata")
    if response_metadata:
        token_usage = _mapping_get(response_metadata, "token_usage")
        if token_usage:
            usage = _usage_from_mapping(token_usage)
            if usage is not None:
                return usage
        raw_usage = _mapping_get(response_metadata, "usage")
        if raw_usage:
            return _usage_from_mapping(raw_usage)
    return None


def extract_finish_reason(message: Any) -> str | None:
    if message is None:
        return None
    response_metadata = getattr(message, "response_metadata", None)
    if response_metadata is None and isinstance(message, Mapping):
        response_metadata = message.get("response_metadata")
    if not response_metadata:
        return None
    reason = _mapping_get(response_metadata, "finish_reason") or _mapping_get(
        response_metadata, "stop_reason"
    )
    return reason if isinstance(reason, str) and reason else None


def extract_request_id(message: Any) -> str | None:
    if message is None:
        return None
    response_metadata = getattr(message, "response_metadata", None)
    if response_metadata is None and isinstance(message, Mapping):
        response_metadata = message.get("response_metadata")
    if not response_metadata:
        return None
    for key in ("request_id", "x_request_id"):
        value = _mapping_get(response_metadata, key)
        if isinstance(value, str) and value:
            return value
    return None


def build_call_meta(
    *,
    provider: str,
    model: str | None,
    latency_ms: float,
    temperature: float | None = None,
    max_tokens: int | None = None,
    prompt_id: str | None = None,
    prompt_version: str | None = None,
    scenario: str | None = None,
    message: Any = None,
    finish_reason: str | None = None,
    request_id: str | None = None,
) -> LLMCallMeta:
    """构造调用摘要：显式参数优先，缺失的 finish_reason/request_id/usage 从响应提取。"""
    return LLMCallMeta(
        provider=provider,
        model=model,
        latency_ms=round(latency_ms, 2),
        temperature=temperature,
        max_tokens=max_tokens,
        prompt_id=prompt_id,
        prompt_version=prompt_version,
        scenario=scenario,
        finish_reason=finish_reason
        if finish_reason is not None
        else extract_finish_reason(message),
        request_id=request_id
        if request_id is not None
        else extract_request_id(message),
        usage=extract_usage(message),
    )


__all__ = [
    "LLMUsage",
    "LLMCallMeta",
    "extract_usage",
    "extract_finish_reason",
    "extract_request_id",
    "build_call_meta",
]

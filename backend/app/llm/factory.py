"""LLM 模型创建工厂（多 provider）。

按调用级 provider/model 创建对应 LangChain Chat 模型，缺省回退环境默认；
首发支持 deepseek 与 qwen（均走 OpenAI 兼容协议）。工厂只负责创建模型，
不封装结构化输出/工具调用的厂商差异（由业务调用方处理）。

配置校验原则：任何未知/错配/非法配置一律抛 ``LLMConfigError``，不静默降级。
模型实例按参数键做有界 TTL 缓存（``LLM_CACHE_TTL_SECONDS``，设为 0 关闭缓存）。
"""

from __future__ import annotations

import hashlib
import json
import math
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import urlparse

from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI

from app.core.config import get_settings
from app.core.logging import get_logger
from app.llm.errors import LLMConfigError

logger = get_logger(__name__)

# extra 中禁止覆盖的基础构造参数，避免绕过 provider/model/api_key 校验
_RESERVED_EXTRA_KEYS = frozenset(
    {
        "model",
        "model_name",
        "base_url",
        "openai_api_base",
        "api_key",
        "openai_api_key",
        "temperature",
        "max_tokens",
    }
)

# 模型实例缓存上限与存储：key -> (过期时间 monotonic, 模型实例)
_CACHE_MAX_SIZE = 64
_model_cache: OrderedDict[tuple[Any, ...], tuple[float, ChatOpenAI]] = OrderedDict()
_cache_lock = threading.Lock()


@dataclass(frozen=True)
class ProviderConfig:
    name: str
    api_key: str
    base_url: str
    default_model: str
    # 该厂商合法模型名前缀，用于拦截跨厂商模型错配
    model_prefixes: tuple[str, ...]
    # 厂商专属默认构造参数（如 qwen 开启 stream_usage 以便流式末尾 chunk 返回 usage）
    default_extra: tuple[tuple[str, Any], ...] = ()


def _provider_configs() -> dict[str, ProviderConfig]:
    settings = get_settings()
    return {
        "deepseek": ProviderConfig(
            name="deepseek",
            api_key=settings.deepseek_api_key,
            base_url=settings.deepseek_base_url,
            default_model=settings.deepseek_model,
            model_prefixes=("deepseek-",),
        ),
        "qwen": ProviderConfig(
            name="qwen",
            api_key=settings.dashscope_api_key,
            # QWEN_BASE_URL 优先；未配置时回退 DASHSCOPE_BASE_URL 兼容端点
            base_url=settings.qwen_base_url or settings.dashscope_base_url,
            default_model=settings.qwen_model,
            model_prefixes=("qwen-",),
            default_extra=(("stream_usage", True),),
        ),
    }


def _supported_models() -> set[str]:
    raw = get_settings().supported_models
    return {model.strip() for model in raw.split(",") if model.strip()}


def _resolve_provider_and_model(
    provider: str | None, model: str | None
) -> tuple[ProviderConfig, str]:
    """解析并校验 provider 与 model，返回 provider 配置和最终模型名（不校验密钥）。"""
    settings = get_settings()
    configs = _provider_configs()

    explicit_provider = provider is not None
    provider_name = (
        provider if explicit_provider else settings.default_llm_provider
    ).strip().lower()
    if not provider_name:
        raise LLMConfigError(
            "未配置默认模型提供方（DEFAULT_LLM_PROVIDER），且调用时未传入 provider"
        )

    config = configs.get(provider_name)
    if config is None:
        supported_providers = "、".join(sorted(configs))
        raise LLMConfigError(
            f"不支持的模型提供方：{provider_name}（可选：{supported_providers}）"
        )

    if model is not None:
        model_name = model.strip()
    elif explicit_provider:
        # 显式指定 provider 但未指定 model 时，使用该 provider 的默认模型
        model_name = config.default_model.strip()
    else:
        model_name = settings.default_model.strip()

    if not model_name:
        raise LLMConfigError(f"provider={provider_name} 未解析到可用模型（模型名为空）")

    allowed_models = _supported_models()
    if model_name not in allowed_models:
        allowed_text = "、".join(sorted(allowed_models)) or "（空）"
        raise LLMConfigError(f"不支持的模型：{model_name}（可选：{allowed_text}）")

    if not model_name.startswith(config.model_prefixes):
        prefixes = "、".join(config.model_prefixes)
        raise LLMConfigError(
            f"模型 {model_name} 不属于模型提供方 {provider_name}"
            f"（该厂商模型前缀：{prefixes}）"
        )

    return config, model_name


def resolve_llm_target(
    provider: str | None = None, model: str | None = None
) -> tuple[str, str]:
    """解析调用目标 (provider, model)，用于调用日志/元数据标注（不校验密钥）。"""
    config, model_name = _resolve_provider_and_model(provider, model)
    return config.name, model_name


def _validate_base_url(provider_name: str, base_url: str | None) -> str:
    url = (base_url or "").strip()
    if not url:
        raise LLMConfigError(
            f"provider={provider_name} 缺少 base_url，请检查环境变量配置"
        )
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise LLMConfigError(
            f"provider={provider_name} 的 base_url 不是合法的 http/https 地址"
        )
    path = parsed.path.rstrip("/")
    if path.endswith("/chat/completions"):
        raise LLMConfigError(
            f"provider={provider_name} 的 base_url 不应包含 /chat/completions 路径"
        )
    return url


def _resolve(
    provider: str | None, model: str | None
) -> tuple[ProviderConfig, str]:
    """解析 provider/model 并校验密钥与 base_url，返回最终配置和模型名。"""
    config, model_name = _resolve_provider_and_model(provider, model)

    api_key = (config.api_key or "").strip()
    if not api_key:
        raise LLMConfigError(
            f"provider={config.name} 缺少 API Key，请检查环境变量配置"
        )
    base_url = _validate_base_url(config.name, config.base_url)

    if api_key != config.api_key or base_url != config.base_url:
        config = replace(config, api_key=api_key, base_url=base_url)
    return config, model_name


def _validate_temperature(temperature: Any) -> float:
    if isinstance(temperature, bool) or not isinstance(temperature, (int, float)):
        raise LLMConfigError("temperature 必须为 0~2 之间的数字")
    value = float(temperature)
    if not math.isfinite(value) or value < 0 or value > 2:
        raise LLMConfigError("temperature 必须在 0~2 之间")
    return value


def _validate_max_tokens(max_tokens: Any) -> int:
    if (
        isinstance(max_tokens, bool)
        or not isinstance(max_tokens, int)
        or max_tokens <= 0
    ):
        raise LLMConfigError("max_tokens 必须为正整数")
    return max_tokens


def _freeze_extra(extra: dict[str, Any] | None) -> str:
    """校验 extra 并序列化为可哈希字符串，作为缓存 key 的一部分。"""
    if extra is None:
        return "{}"
    if not isinstance(extra, dict):
        raise LLMConfigError("extra 必须为字典")
    if not extra:
        return "{}"
    reserved = sorted(_RESERVED_EXTRA_KEYS.intersection(extra))
    if reserved:
        raise LLMConfigError(f"extra 不允许覆盖基础参数：{'、'.join(reserved)}")
    try:
        return json.dumps(extra, sort_keys=True, ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        raise LLMConfigError(f"extra 无法序列化：{exc}") from exc


def _build_cache_key(
    *,
    provider: str,
    model: str,
    base_url: str,
    api_key: str,
    temperature: float,
    max_tokens: int,
    timeout_seconds: float,
    max_retries: int,
    extra_json: str,
) -> tuple[Any, ...]:
    # 不在内存 key 中保存明文密钥，仅保存不可逆摘要
    api_key_digest = hashlib.sha256(api_key.encode("utf-8")).hexdigest()
    return (
        provider,
        model,
        base_url,
        api_key_digest,
        temperature,
        max_tokens,
        timeout_seconds,
        max_retries,
        extra_json,
    )


def _get_cached(key: tuple[Any, ...]) -> ChatOpenAI | None:
    ttl = get_settings().llm_cache_ttl_seconds
    if ttl <= 0:
        return None
    now = time.monotonic()
    with _cache_lock:
        item = _model_cache.get(key)
        if item is None:
            return None
        expires_at, model_obj = item
        if expires_at <= now:
            _model_cache.pop(key, None)
            return None
        _model_cache.move_to_end(key)
        return model_obj


def _put_cached(key: tuple[Any, ...], model_obj: ChatOpenAI) -> None:
    ttl = get_settings().llm_cache_ttl_seconds
    if ttl <= 0:
        return
    now = time.monotonic()
    with _cache_lock:
        expired_keys = [k for k, (exp, _) in _model_cache.items() if exp <= now]
        for expired_key in expired_keys:
            _model_cache.pop(expired_key, None)
        _model_cache[key] = (now + ttl, model_obj)
        _model_cache.move_to_end(key)
        while len(_model_cache) > _CACHE_MAX_SIZE:
            _model_cache.popitem(last=False)


def _build_chat_model(
    *,
    provider: str,
    model: str,
    base_url: str,
    api_key: str,
    temperature: float,
    max_tokens: int,
    timeout_seconds: float,
    max_retries: int,
    extra_json: str,
) -> ChatOpenAI:
    extra = json.loads(extra_json)
    model_obj = ChatOpenAI(
        model=model,
        base_url=base_url,
        api_key=api_key,
        temperature=temperature,
        max_tokens=max_tokens,
        timeout=timeout_seconds,
        max_retries=max_retries,
        **extra,
    )
    logger.info(
        "创建 LLM 模型：provider=%s, model=%s, timeout=%ss, max_retries=%s",
        provider,
        model,
        timeout_seconds,
        max_retries,
    )
    return model_obj


def create_chat_model(
    provider: str | None = None,
    model: str | None = None,
    *,
    temperature: float = 0.4,
    max_tokens: int = 4096,
    extra: dict[str, Any] | None = None,
) -> BaseChatModel:
    """创建 Chat 模型实例（命中缓存时复用已有实例）。

    解析优先级：显式 provider > DEFAULT_LLM_PROVIDER；显式 model >
    （显式 provider 时取该 provider 默认模型）> DEFAULT_MODEL。
    配置错误时抛 LLMConfigError，不静默降级。
    """
    config, resolved_model = _resolve(provider, model)
    validated_temperature = _validate_temperature(temperature)
    validated_max_tokens = _validate_max_tokens(max_tokens)

    settings = get_settings()
    if extra is not None and not isinstance(extra, dict):
        raise LLMConfigError("extra 必须为字典")
    # 厂商默认构造参数在前，调用方 extra 可覆盖（如显式关闭 stream_usage）
    merged_extra = {**dict(config.default_extra), **(extra or {})}
    extra_json = _freeze_extra(merged_extra)

    cache_key = _build_cache_key(
        provider=config.name,
        model=resolved_model,
        base_url=config.base_url,
        api_key=config.api_key,
        temperature=validated_temperature,
        max_tokens=validated_max_tokens,
        timeout_seconds=settings.llm_timeout_seconds,
        max_retries=settings.llm_max_retries,
        extra_json=extra_json,
    )
    cached = _get_cached(cache_key)
    if cached is not None:
        return cached

    model_obj = _build_chat_model(
        provider=config.name,
        model=resolved_model,
        base_url=config.base_url,
        api_key=config.api_key,
        temperature=validated_temperature,
        max_tokens=validated_max_tokens,
        timeout_seconds=settings.llm_timeout_seconds,
        max_retries=settings.llm_max_retries,
        extra_json=extra_json,
    )
    _put_cached(cache_key, model_obj)
    return model_obj


def clear_llm_cache() -> None:
    """清空模型实例缓存（测试或配置变更时使用）。"""
    with _cache_lock:
        _model_cache.clear()


__all__ = [
    "ProviderConfig",
    "create_chat_model",
    "clear_llm_cache",
    "resolve_llm_target",
]

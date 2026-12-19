"""LLM 模型创建工厂（多 provider）。

按调用级 provider/model 创建对应 LangChain Chat 模型，缺省回退环境默认；
首发支持 deepseek 与 qwen（均走 OpenAI 兼容协议）。工厂只负责创建模型，
不封装结构化输出/工具调用的厂商差异（由业务调用方处理）。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI

from app.common.exceptions import LLMConfigError
from app.core.config import get_settings
from app.core.logging import get_logger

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


@dataclass(frozen=True)
class ProviderConfig:
    name: str
    api_key: str
    base_url: str
    default_model: str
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
        ),
        "qwen": ProviderConfig(
            name="qwen",
            api_key=settings.dashscope_api_key,
            # QWEN_BASE_URL 优先；未配置时回退 DASHSCOPE_BASE_URL 兼容端点
            base_url=settings.qwen_base_url or settings.dashscope_base_url,
            default_model=settings.qwen_model,
            default_extra=(("stream_usage", True),),
        ),
    }


def _supported_models() -> set[str]:
    raw = get_settings().supported_models
    return {model.strip() for model in raw.split(",") if model.strip()}


def _resolve(provider: str | None, model: str | None) -> tuple[ProviderConfig, str]:
    """解析并校验 provider 与 model，返回 provider 配置和最终模型名。"""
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

    if not config.api_key:
        raise LLMConfigError(f"provider={provider_name} 缺少 API Key，请检查环境变量配置")
    if not config.base_url:
        raise LLMConfigError(f"provider={provider_name} 缺少 base_url，请检查环境变量配置")

    return config, model_name


def _freeze_extra(extra: dict[str, Any] | None) -> str:
    """校验 extra 并序列化为可哈希字符串，作为缓存 key 的一部分。"""
    if not extra:
        return "{}"
    reserved = sorted(_RESERVED_EXTRA_KEYS.intersection(extra))
    if reserved:
        raise LLMConfigError(f"extra 不允许覆盖基础参数：{'、'.join(reserved)}")
    try:
        return json.dumps(extra, sort_keys=True, ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        raise LLMConfigError(f"extra 无法序列化：{exc}") from exc


@lru_cache(maxsize=64)
def _build_chat_model(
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
    """创建 Chat 模型实例。

    解析优先级：显式 provider > DEFAULT_LLM_PROVIDER；显式 model >
    （显式 provider 时取该 provider 默认模型）> DEFAULT_MODEL。
    配置错误时抛 LLMConfigError，不静默降级。
    """
    config, resolved_model = _resolve(provider, model)
    settings = get_settings()
    # 厂商默认构造参数在前，调用方 extra 可覆盖（如显式关闭 stream_usage）
    merged_extra = {**dict(config.default_extra), **(extra or {})}
    extra_json = _freeze_extra(merged_extra)
    return _build_chat_model(
        config.name,
        resolved_model,
        config.base_url,
        config.api_key,
        temperature,
        max_tokens,
        settings.llm_timeout_seconds,
        settings.llm_max_retries,
        extra_json,
    )


def clear_llm_cache() -> None:
    """清空模型实例缓存（测试或配置变更时使用）。"""
    _build_chat_model.cache_clear()

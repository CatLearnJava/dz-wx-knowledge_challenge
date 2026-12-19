"""LLM 模型创建工厂单测（不访问外部 API）。"""

from __future__ import annotations

import pytest
from langchain_openai import ChatOpenAI

from app.common.exceptions import LLMConfigError
from app.common.llm_factory import clear_llm_cache, create_chat_model
from app.core.config import settings


@pytest.fixture(autouse=True)
def _clean_cache():
    clear_llm_cache()
    yield
    clear_llm_cache()


@pytest.fixture
def configured(monkeypatch):
    """给定可预测的双 provider 配置，隔离本机 .env 真实值。"""
    monkeypatch.setattr(settings, "default_llm_provider", "deepseek")
    monkeypatch.setattr(settings, "default_model", "deepseek-chat")
    monkeypatch.setattr(settings, "supported_models", "deepseek-chat,qwen-plus")

    monkeypatch.setattr(settings, "deepseek_api_key", "fake-deepseek-key")
    monkeypatch.setattr(settings, "deepseek_base_url", "https://api.deepseek.com")
    monkeypatch.setattr(settings, "deepseek_model", "deepseek-chat")

    monkeypatch.setattr(settings, "dashscope_api_key", "fake-dashscope-key")
    monkeypatch.setattr(
        settings,
        "dashscope_base_url",
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
    )
    monkeypatch.setattr(settings, "qwen_base_url", "")
    monkeypatch.setattr(settings, "qwen_model", "qwen-plus")

    monkeypatch.setattr(settings, "llm_timeout_seconds", 60.0)
    monkeypatch.setattr(settings, "llm_max_retries", 2)


def test_create_deepseek_model(configured):
    model = create_chat_model(provider="deepseek")

    assert isinstance(model, ChatOpenAI)
    assert model.model_name == "deepseek-chat"
    assert model.openai_api_base == "https://api.deepseek.com"
    assert model.openai_api_key.get_secret_value() == "fake-deepseek-key"
    assert model.temperature == 0.4
    assert model.max_tokens == 4096
    assert model.request_timeout == 60.0
    assert model.max_retries == 2
    assert model.stream_usage is None


def test_create_qwen_model_uses_dashscope_key_and_qwen_base_url(
    configured, monkeypatch
):
    monkeypatch.setattr(settings, "qwen_base_url", "https://qwen.example.com/v1")

    model = create_chat_model(provider="qwen")

    assert isinstance(model, ChatOpenAI)
    assert model.model_name == "qwen-plus"
    assert model.openai_api_base == "https://qwen.example.com/v1"
    assert model.openai_api_key.get_secret_value() == "fake-dashscope-key"
    # qwen 默认开启 stream_usage，流式末尾 chunk 可拿到 usage
    assert model.stream_usage is True


def test_qwen_base_url_falls_back_to_dashscope_base_url(configured):
    model = create_chat_model(provider="qwen")
    assert (
        model.openai_api_base
        == "https://dashscope.aliyuncs.com/compatible-mode/v1"
    )


def test_provider_name_is_normalized(configured):
    model = create_chat_model(provider="  DeepSeek  ")
    assert model.model_name == "deepseek-chat"


def test_no_args_uses_env_defaults(configured, monkeypatch):
    monkeypatch.setattr(settings, "default_llm_provider", "qwen")
    monkeypatch.setattr(settings, "default_model", "qwen-plus")

    model = create_chat_model()

    assert model.model_name == "qwen-plus"
    assert model.openai_api_key.get_secret_value() == "fake-dashscope-key"


def test_explicit_provider_without_model_uses_provider_default(
    configured, monkeypatch
):
    monkeypatch.setattr(settings, "supported_models", "deepseek-chat,qwen-max")
    monkeypatch.setattr(settings, "qwen_model", "qwen-max")
    monkeypatch.setattr(settings, "default_model", "deepseek-chat")

    model = create_chat_model(provider="qwen")

    assert model.model_name == "qwen-max"


def test_explicit_model_overrides_defaults(configured, monkeypatch):
    monkeypatch.setattr(
        settings, "supported_models", "deepseek-chat,qwen-plus,qwen-max"
    )

    model = create_chat_model(provider="qwen", model="qwen-max")

    assert model.model_name == "qwen-max"


def test_unsupported_provider_raises(configured):
    with pytest.raises(LLMConfigError, match="不支持的模型提供方：openai"):
        create_chat_model(provider="openai")


def test_unsupported_model_raises(configured):
    with pytest.raises(LLMConfigError, match="不支持的模型：gpt-4o"):
        create_chat_model(provider="deepseek", model="gpt-4o")


def test_missing_default_provider_raises(configured, monkeypatch):
    monkeypatch.setattr(settings, "default_llm_provider", "")
    with pytest.raises(LLMConfigError, match="未配置默认模型提供方"):
        create_chat_model()


def test_missing_api_key_raises(configured, monkeypatch):
    monkeypatch.setattr(settings, "deepseek_api_key", "")
    with pytest.raises(LLMConfigError, match="provider=deepseek 缺少 API Key"):
        create_chat_model(provider="deepseek")


def test_missing_api_key_for_qwen_raises(configured, monkeypatch):
    monkeypatch.setattr(settings, "dashscope_api_key", "")
    with pytest.raises(LLMConfigError, match="provider=qwen 缺少 API Key"):
        create_chat_model(provider="qwen")


def test_missing_base_url_raises(configured, monkeypatch):
    monkeypatch.setattr(settings, "deepseek_base_url", "")
    with pytest.raises(LLMConfigError, match="provider=deepseek 缺少 base_url"):
        create_chat_model(provider="deepseek")


def test_missing_qwen_base_urls_raises(configured, monkeypatch):
    monkeypatch.setattr(settings, "qwen_base_url", "")
    monkeypatch.setattr(settings, "dashscope_base_url", "")
    with pytest.raises(LLMConfigError, match="provider=qwen 缺少 base_url"):
        create_chat_model(provider="qwen")


def test_extra_params_are_passed_through(configured):
    model = create_chat_model(
        provider="deepseek",
        temperature=0.2,
        max_tokens=1024,
        extra={"extra_body": {"enable_thinking": False}, "top_p": 0.8},
    )

    assert model.temperature == 0.2
    assert model.max_tokens == 1024
    assert model.extra_body == {"enable_thinking": False}
    assert model.top_p == 0.8


@pytest.mark.parametrize(
    "extra",
    [
        {"api_key": "evil"},
        {"model": "other"},
        {"base_url": "http://evil"},
        {"temperature": 1.0},
    ],
)
def test_extra_cannot_override_base_params(configured, extra):
    with pytest.raises(LLMConfigError, match="extra 不允许覆盖基础参数"):
        create_chat_model(provider="deepseek", extra=extra)


def test_non_serializable_extra_raises(configured):
    with pytest.raises(LLMConfigError, match="extra 无法序列化"):
        create_chat_model(provider="deepseek", extra={"bad": object()})


def test_cache_reuse_and_clear(configured):
    first = create_chat_model(provider="deepseek")
    second = create_chat_model(provider="deepseek")
    assert first is second

    clear_llm_cache()
    third = create_chat_model(provider="deepseek")
    assert third is not first


def test_different_model_does_not_reuse_cache(configured, monkeypatch):
    monkeypatch.setattr(
        settings, "supported_models", "deepseek-chat,qwen-plus,qwen-max"
    )
    first = create_chat_model(provider="qwen", model="qwen-plus")
    second = create_chat_model(provider="qwen", model="qwen-max")
    assert first is not second


def test_timeout_and_retries_from_settings(configured, monkeypatch):
    monkeypatch.setattr(settings, "llm_timeout_seconds", 12.5)
    monkeypatch.setattr(settings, "llm_max_retries", 5)

    model = create_chat_model(provider="deepseek")

    assert model.request_timeout == 12.5
    assert model.max_retries == 5


def test_extra_can_override_provider_default(configured):
    model = create_chat_model(provider="qwen", extra={"stream_usage": False})
    assert model.stream_usage is False


def test_cache_invalidates_when_timeout_changes(configured, monkeypatch):
    first = create_chat_model(provider="deepseek")
    monkeypatch.setattr(settings, "llm_timeout_seconds", 30.0)
    second = create_chat_model(provider="deepseek")
    assert second is not first
    assert second.request_timeout == 30.0


def test_cache_invalidates_when_retries_change(configured, monkeypatch):
    first = create_chat_model(provider="deepseek")
    monkeypatch.setattr(settings, "llm_max_retries", 0)
    second = create_chat_model(provider="deepseek")
    assert second is not first
    assert second.max_retries == 0

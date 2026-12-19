"""出题 LLM 封装单测（mock 模型工厂，验证结构化输出调用与异常归一化）。"""

from __future__ import annotations

import httpx
import pytest
from langchain_core.exceptions import OutputParserException
from langchain_core.runnables import RunnableLambda

from app.core.config import settings
from app.llm.errors import (
    LLMProviderError,
    LLMProviderResponseParseError,
    LLMProviderTimeoutError,
)
from app.modules.quiz import llm as quiz_llm
from app.modules.quiz.llm_output_schemas import QuizOutput


def make_quiz_output() -> QuizOutput:
    return QuizOutput(
        title="Python 函数基础",
        summary="考察函数定义与调用",
        questions=[
            {
                "id": "q1",
                "type": "single",
                "stem": "Python 中用于定义函数的关键字是？",
                "options": [
                    {"key": "A", "text": "def"},
                    {"key": "B", "text": "func"},
                ],
                "answer": ["A"],
                "explanation": "def 用于定义函数。",
                "knowledge_point": "函数定义",
                "difficulty": "easy",
            }
        ],
    )


class FakeMessage:
    def __init__(self) -> None:
        self.usage_metadata = {
            "input_tokens": 120,
            "output_tokens": 80,
            "total_tokens": 200,
        }
        self.response_metadata = {
            "finish_reason": "tool_calls",
            "request_id": "req-test-1",
        }


@pytest.fixture(autouse=True)
def _predictable_target(monkeypatch):
    """固定默认调用目标，避免受本机 .env 影响。"""
    monkeypatch.setattr(settings, "default_llm_provider", "deepseek")
    monkeypatch.setattr(settings, "default_model", "deepseek-chat")
    monkeypatch.setattr(settings, "supported_models", "deepseek-chat,qwen-plus")


async def test_generate_quiz_uses_factory_and_function_calling(monkeypatch):
    output = make_quiz_output()
    captured: dict = {}

    async def fake_structured(prompt_value):
        captured["prompt_value"] = prompt_value
        return {"raw": FakeMessage(), "parsed": output, "parsing_error": None}

    class FakeModel:
        def with_structured_output(self, schema, **kwargs):
            captured["schema"] = schema
            captured["kwargs"] = kwargs
            return RunnableLambda(fake_structured)

    def fake_create_chat_model(**kwargs):
        captured["factory_kwargs"] = kwargs
        return FakeModel()

    monkeypatch.setattr(quiz_llm, "create_chat_model", fake_create_chat_model)

    result = await quiz_llm.generate_quiz(
        user_input="Python 函数", question_count=3, difficulty="easy"
    )

    assert result is output
    assert captured["factory_kwargs"] == {
        "provider": "deepseek",
        "model": "deepseek-chat",
        "temperature": 0.4,
    }
    assert captured["schema"] is QuizOutput
    assert captured["kwargs"] == {
        "method": "function_calling",
        "include_raw": True,
    }

    prompt_text = str(captured["prompt_value"])
    assert "Python 函数" in prompt_text
    assert "3" in prompt_text
    assert "easy" in prompt_text


async def test_generate_quiz_plain_result_still_supported(monkeypatch):
    output = make_quiz_output()

    async def fake_structured(prompt_value):
        return output

    class FakeModel:
        def with_structured_output(self, schema, **kwargs):
            return RunnableLambda(fake_structured)

    monkeypatch.setattr(
        quiz_llm, "create_chat_model", lambda **kwargs: FakeModel()
    )

    result = await quiz_llm.generate_quiz(user_input="Python 函数")
    assert result is output


async def test_generate_quiz_structured_parsing_error_raises(monkeypatch):
    async def fake_structured(prompt_value):
        return {
            "raw": FakeMessage(),
            "parsed": None,
            "parsing_error": OutputParserException("bad structured output"),
        }

    class FakeModel:
        def with_structured_output(self, schema, **kwargs):
            return RunnableLambda(fake_structured)

    monkeypatch.setattr(
        quiz_llm, "create_chat_model", lambda **kwargs: FakeModel()
    )

    with pytest.raises(LLMProviderResponseParseError) as exc_info:
        await quiz_llm.generate_quiz(user_input="Python 函数")

    error = exc_info.value
    assert error.message == "大模型响应解析失败"
    assert error.provider == "deepseek"
    assert error.model == "deepseek-chat"


async def test_generate_quiz_translates_unknown_error(monkeypatch):
    async def failing_structured(prompt_value):
        raise ValueError("bad structured output")

    class FakeModel:
        def with_structured_output(self, schema, **kwargs):
            return RunnableLambda(failing_structured)

    monkeypatch.setattr(
        quiz_llm, "create_chat_model", lambda **kwargs: FakeModel()
    )

    with pytest.raises(LLMProviderError) as exc_info:
        await quiz_llm.generate_quiz(user_input="Python 函数")

    error = exc_info.value
    assert type(error) is LLMProviderError
    assert error.message == "大模型调用失败"
    assert error.raw_error == "bad structured output"
    assert error.provider == "deepseek"
    assert error.model == "deepseek-chat"


async def test_generate_quiz_translates_timeout_error(monkeypatch):
    async def failing_structured(prompt_value):
        raise httpx.ReadTimeout(
            "read timeout", request=httpx.Request("POST", "https://example.com")
        )

    class FakeModel:
        def with_structured_output(self, schema, **kwargs):
            return RunnableLambda(failing_structured)

    monkeypatch.setattr(
        quiz_llm, "create_chat_model", lambda **kwargs: FakeModel()
    )

    with pytest.raises(LLMProviderTimeoutError) as exc_info:
        await quiz_llm.generate_quiz(user_input="Python 函数")

    error = exc_info.value
    assert error.message == "大模型调用超时"
    assert error.raw_error == "read timeout"

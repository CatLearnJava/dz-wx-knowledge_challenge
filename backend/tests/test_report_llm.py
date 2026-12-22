"""报告 Prompt 与 LLM 封装单测（mock 模型工厂，验证结构化输出调用与异常归一化）。"""

from __future__ import annotations

import httpx
import pytest
from langchain_core.exceptions import OutputParserException
from langchain_core.runnables import RunnableLambda

from app.core.config import settings
from app.llm.errors import (
    LLMProviderResponseParseError,
    LLMProviderTimeoutError,
)
from app.modules.quiz.schemas import AnswerRecord, Question
from app.modules.report import llm as report_llm
from app.modules.report.llm_output_schemas import ReportOutput
from app.prompts.registry import prompt_registry
from app.prompts.renderer import PromptRenderError, render_prompt


def make_questions() -> list[Question]:
    return [
        Question(
            id="q1",
            type="single",
            stem="Python 中用于定义函数的关键字是？",
            options=[
                {"key": "A", "text": "def"},
                {"key": "B", "text": "func"},
            ],
            answer=["A"],
            explanation="def 用于定义函数。",
            knowledge_point="函数定义",
            difficulty="easy",
        )
    ]


def make_answer_records() -> list[AnswerRecord]:
    return [
        AnswerRecord(
            question_id="q1",
            selected_answers=["A"],
            is_correct=True,
            duration_ms=4100,
        )
    ]


def make_score_summary() -> dict:
    return {
        "total": 1,
        "correct": 1,
        "wrong": 0,
        "accuracy": 100,
        "avg_duration_ms": 4100,
    }


def make_report_output() -> ReportOutput:
    return ReportOutput(
        accuracy=100,
        mastered_points=["函数定义"],
        weak_points=[],
        three_line_summary=["总结一", "总结二", "总结三"],
        advice=["多做练习"],
        share_quote="学习是最好的投资",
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
            "request_id": "req-report-test-1",
        }


@pytest.fixture(autouse=True)
def _predictable_target(monkeypatch):
    """固定默认调用目标，避免受本机 .env 影响。"""
    monkeypatch.setattr(settings, "default_llm_provider", "deepseek")
    monkeypatch.setattr(settings, "default_model", "deepseek-chat")
    monkeypatch.setattr(settings, "supported_models", "deepseek-chat,qwen-plus")


def test_report_prompt_registered_and_renders_variables():
    prompt = prompt_registry.get("report_generate")
    assert prompt.version == "v1"
    assert prompt.scenario.value == "report_generate"
    assert prompt.required_variables == [
        "topic",
        "quiz_json",
        "answer_records",
        "score_summary",
    ]

    messages = render_prompt(
        prompt=prompt,
        variables={
            "topic": "Python 函数",
            "quiz_json": '[{"id": "q1"}]',
            "answer_records": '[{"question_id": "q1"}]',
            "score_summary": '{"accuracy": 100}',
        },
    )
    assert [message.type for message in messages] == ["system", "human"]
    user_content = messages[1].content
    assert "Python 函数" in user_content
    assert '"accuracy": 80' in user_content
    assert "Markdown" in messages[0].content

    with pytest.raises(PromptRenderError):
        render_prompt(prompt=prompt, variables={"topic": "Python 函数"})


async def test_generate_report_uses_factory_and_function_calling(monkeypatch):
    output = make_report_output()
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

    monkeypatch.setattr(report_llm, "create_chat_model", fake_create_chat_model)

    result, meta = await report_llm.generate_report_with_meta(
        topic="Python 函数",
        questions=make_questions(),
        answer_records=make_answer_records(),
        score_summary=make_score_summary(),
    )

    assert result is output
    assert captured["factory_kwargs"] == {
        "provider": "deepseek",
        "model": "deepseek-chat",
        "temperature": 0.5,
    }
    assert captured["schema"] is ReportOutput
    assert captured["kwargs"] == {
        "method": "function_calling",
        "include_raw": True,
    }

    prompt_text = str(captured["prompt_value"])
    assert "Python 函数" in prompt_text
    assert "def 用于定义函数" in prompt_text
    assert '"accuracy": 100' in prompt_text
    assert meta.prompt_id == "report_generate"
    assert meta.prompt_version == "v1"
    assert meta.scenario == "report_generate"
    assert meta.usage is not None
    assert meta.usage.total_tokens == 200


async def test_generate_report_plain_result_still_supported(monkeypatch):
    output = make_report_output()

    async def fake_structured(prompt_value):
        return output

    class FakeModel:
        def with_structured_output(self, schema, **kwargs):
            return RunnableLambda(fake_structured)

    monkeypatch.setattr(
        report_llm, "create_chat_model", lambda **kwargs: FakeModel()
    )

    result = await report_llm.generate_report(
        topic="Python 函数",
        questions=make_questions(),
        answer_records=make_answer_records(),
        score_summary=make_score_summary(),
    )
    assert result is output


async def test_generate_report_structured_parsing_error_raises(monkeypatch):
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
        report_llm, "create_chat_model", lambda **kwargs: FakeModel()
    )

    with pytest.raises(LLMProviderResponseParseError) as exc_info:
        await report_llm.generate_report(
            topic="Python 函数",
            questions=make_questions(),
            answer_records=make_answer_records(),
            score_summary=make_score_summary(),
        )

    error = exc_info.value
    assert error.message == "大模型响应解析失败"
    assert error.provider == "deepseek"
    assert error.model == "deepseek-chat"


async def test_generate_report_translates_timeout_error(monkeypatch):
    async def failing_structured(prompt_value):
        raise httpx.ReadTimeout(
            "read timeout", request=httpx.Request("POST", "https://example.com")
        )

    class FakeModel:
        def with_structured_output(self, schema, **kwargs):
            return RunnableLambda(failing_structured)

    monkeypatch.setattr(
        report_llm, "create_chat_model", lambda **kwargs: FakeModel()
    )

    with pytest.raises(LLMProviderTimeoutError) as exc_info:
        await report_llm.generate_report(
            topic="Python 函数",
            questions=make_questions(),
            answer_records=make_answer_records(),
            score_summary=make_score_summary(),
        )

    error = exc_info.value
    assert error.message == "大模型调用超时"
    assert error.raw_error == "read timeout"

"""出题 LLM 封装单测（mock ChatOpenAI，验证结构化输出调用与异常传播）。"""

from __future__ import annotations

import pytest
from langchain_core.runnables import RunnableLambda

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


async def test_generate_quiz_uses_function_calling_structured_output(monkeypatch):
    output = make_quiz_output()
    captured: dict = {}

    async def fake_structured(prompt_value):
        captured["prompt_value"] = prompt_value
        return output

    class FakeModel:
        def with_structured_output(self, schema, **kwargs):
            captured["schema"] = schema
            captured["kwargs"] = kwargs
            return RunnableLambda(fake_structured)

    monkeypatch.setattr(
        quiz_llm, "get_chat_model", lambda temperature=0.4: FakeModel()
    )

    result = await quiz_llm.generate_quiz(
        user_input="Python 函数", question_count=3, difficulty="easy"
    )

    assert result is output
    assert captured["schema"] is QuizOutput
    assert captured["kwargs"] == {"method": "function_calling"}

    prompt_text = str(captured["prompt_value"])
    assert "Python 函数" in prompt_text
    assert "3" in prompt_text
    assert "easy" in prompt_text


async def test_generate_quiz_propagates_structured_output_error(monkeypatch):
    async def failing_structured(prompt_value):
        raise ValueError("bad structured output")

    class FakeModel:
        def with_structured_output(self, schema, **kwargs):
            return RunnableLambda(failing_structured)

    monkeypatch.setattr(
        quiz_llm, "get_chat_model", lambda temperature=0.4: FakeModel()
    )

    with pytest.raises(ValueError, match="bad structured output"):
        await quiz_llm.generate_quiz(user_input="Python 函数")

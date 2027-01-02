"""出题契约模型单测"""

import json

import pytest
from pydantic import ValidationError

from app.modules.quiz.llm_output_schemas import QuizOutput
from app.modules.quiz.schemas import (
    Question,
    QuestionOption,
    QuizGenerateRequest,
    QuizGenerateResponse,
)


def make_question(**overrides):
    data = {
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
    data.update(overrides)
    return data


# ---- QuestionOption ----


def test_question_option_requires_key_and_text():
    opt = QuestionOption(key="A", text="选项 A")
    assert opt.model_dump() == {"key": "A", "text": "选项 A"}
    with pytest.raises(ValidationError):
        QuestionOption(key="A")


# ---- Question ----


def test_question_defaults_and_fields():
    q = Question(**make_question())
    assert q.image_url is None
    assert q.image_failed is False
    assert q.model_dump() == {
        **make_question(),
        "image_url": None,
        "image_failed": False,
    }


@pytest.mark.parametrize("qtype", ["single", "multiple", "judge"])
def test_question_valid_types(qtype):
    assert Question(**make_question(type=qtype)).type == qtype


def test_question_invalid_type_rejected():
    with pytest.raises(ValidationError):
        Question(**make_question(type="essay"))


@pytest.mark.parametrize("difficulty", ["easy", "medium", "hard"])
def test_question_valid_difficulties(difficulty):
    assert Question(**make_question(difficulty=difficulty)).difficulty == difficulty


def test_question_invalid_difficulty_rejected():
    with pytest.raises(ValidationError):
        Question(**make_question(difficulty="mixed"))


def test_question_image_url_optional():
    q = Question(**make_question(image_url="https://example.com/a.png"))
    assert q.image_url == "https://example.com/a.png"


def test_question_extra_fields_ignored():
    q = Question(**make_question(extra_field="ignored"))
    assert "extra_field" not in q.model_dump()


# ---- QuizOutput ----


def test_quiz_output():
    out = QuizOutput(
        title="Python 基础",
        summary="考察函数定义",
        questions=[make_question()],
    )
    assert out.title == "Python 基础"
    assert out.summary == "考察函数定义"
    assert len(out.questions) == 1
    assert isinstance(out.questions[0], Question)


def test_quiz_output_requires_fields():
    with pytest.raises(ValidationError):
        QuizOutput(title="t", summary="s")


# ---- QuizGenerateRequest ----


def test_request_defaults():
    req = QuizGenerateRequest(user_input="Python 函数")
    assert req.question_count == 5
    assert req.difficulty == "mixed"
    assert req.doc_id is None
    assert req.generate_images is False


def test_request_user_input_boundaries():
    assert QuizGenerateRequest(user_input="a").user_input == "a"
    assert len(QuizGenerateRequest(user_input="a" * 2000).user_input) == 2000
    with pytest.raises(ValidationError):
        QuizGenerateRequest(user_input="")
    with pytest.raises(ValidationError):
        QuizGenerateRequest(user_input="a" * 2001)


@pytest.mark.parametrize("count", [3, 5, 10])
def test_request_question_count_valid(count):
    assert QuizGenerateRequest(user_input="x", question_count=count).question_count == count


@pytest.mark.parametrize("count", [2, 11])
def test_request_question_count_out_of_range(count):
    with pytest.raises(ValidationError):
        QuizGenerateRequest(user_input="x", question_count=count)


def test_request_question_count_rejects_non_int():
    with pytest.raises(ValidationError):
        QuizGenerateRequest(user_input="x", question_count="five")


@pytest.mark.parametrize("difficulty", ["easy", "medium", "hard", "mixed"])
def test_request_valid_difficulty(difficulty):
    assert QuizGenerateRequest(user_input="x", difficulty=difficulty).difficulty == difficulty


def test_request_invalid_difficulty_rejected():
    with pytest.raises(ValidationError):
        QuizGenerateRequest(user_input="x", difficulty="impossible")


def test_request_missing_user_input_rejected():
    with pytest.raises(ValidationError):
        QuizGenerateRequest()


def test_request_extra_fields_ignored():
    req = QuizGenerateRequest(user_input="x", unknown="ignored")
    assert "unknown" not in req.model_dump()


# ---- QuizGenerateResponse ----


def test_response_defaults():
    resp = QuizGenerateResponse(
        quiz_id="quiz_1",
        title="Python 基础",
        summary="摘要",
        questions=[make_question()],
    )
    assert resp.image_notice is None
    assert len(resp.questions) == 1


def test_response_requires_core_fields():
    with pytest.raises(ValidationError):
        QuizGenerateResponse(quiz_id="quiz_1")
    with pytest.raises(ValidationError):
        QuizGenerateResponse(quiz_id="quiz_1", title="t", summary="s")


def test_response_json_roundtrip():
    resp = QuizGenerateResponse(
        quiz_id="quiz_1",
        title="Python 基础",
        summary="摘要",
        questions=[make_question()],
        image_notice="部分题目未配图",
    )
    payload = json.loads(resp.model_dump_json())
    assert set(payload.keys()) == {
        "quiz_id",
        "title",
        "summary",
        "questions",
        "image_notice",
    }
    assert QuizGenerateResponse.model_validate(payload) == resp

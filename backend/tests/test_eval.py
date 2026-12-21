"""T06 Prompt 离线评测基础层单测（不调用真实 LLM）。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from langchain_core.runnables import RunnableLambda

from app.eval.cli import build_parser
from app.eval.metrics import aggregate_records, evaluate_quiz_metrics
from app.eval.report import render_markdown_report
from app.eval.runner import (
    DEFAULT_DATASET_PATH,
    evaluate_quiz_versions,
    load_eval_cases,
)
from app.eval.schemas import CaseEvalRecord, EvalCase
from app.llm import LLMCallMeta, LLMUsage, run_llm_call
from app.llm.errors import LLMProviderError, LLMProviderResponseParseError
from app.modules.quiz import llm as quiz_llm
from app.modules.quiz.llm_output_schemas import QuizOutput


def make_question(**overrides) -> dict:
    payload = {
        "id": "q1",
        "type": "single",
        "stem": "默认题干",
        "options": [
            {"key": "A", "text": "选项 A"},
            {"key": "B", "text": "选项 B"},
        ],
        "answer": ["A"],
        "explanation": "解析",
        "knowledge_point": "知识点",
        "difficulty": "medium",
    }
    payload.update(overrides)
    return payload


def make_perfect_output(difficulty: str = "medium") -> QuizOutput:
    return QuizOutput(
        title="测试题库",
        summary="测试摘要",
        questions=[
            make_question(id="q1", type="single", stem="单选题干", difficulty=difficulty),
            make_question(
                id="q2",
                type="multiple",
                stem="多选题干",
                options=[
                    {"key": "A", "text": "A"},
                    {"key": "B", "text": "B"},
                    {"key": "C", "text": "C"},
                ],
                answer=["A", "C"],
                difficulty=difficulty,
            ),
            make_question(
                id="q3",
                type="judge",
                stem="判断题干",
                options=[
                    {"key": "A", "text": "正确"},
                    {"key": "B", "text": "错误"},
                ],
                answer=["A"],
                difficulty=difficulty,
            ),
        ],
    )


def make_fake_meta(**overrides) -> LLMCallMeta:
    payload = {
        "provider": "fake",
        "model": "fake-model",
        "latency_ms": 123.4,
        "finish_reason": "stop",
        "usage": LLMUsage(prompt_tokens=10, completion_tokens=20, total_tokens=30),
    }
    payload.update(overrides)
    return LLMCallMeta(**payload)


def test_default_dataset_loads_cases():
    cases = load_eval_cases(DEFAULT_DATASET_PATH)
    assert len(cases) == 6
    assert len({case.case_id for case in cases}) == len(cases)
    assert all(3 <= case.question_count <= 10 for case in cases)
    assert {case.difficulty for case in cases} == {"easy", "medium", "hard", "mixed"}


def test_load_eval_cases_rejects_bad_jsonl(tmp_path: Path):
    bad_line = tmp_path / "bad.jsonl"
    bad_line.write_text('{"case_id": "a"}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="格式错误"):
        load_eval_cases(bad_line)

    duplicate = tmp_path / "dup.jsonl"
    line = json.dumps(
        {"case_id": "dup", "user_input": "Redis", "question_count": 3, "difficulty": "easy"}
    )
    duplicate.write_text(f"{line}\n{line}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="重复"):
        load_eval_cases(duplicate)

    empty = tmp_path / "empty.jsonl"
    empty.write_text("\n\n", encoding="utf-8")
    with pytest.raises(ValueError, match="为空"):
        load_eval_cases(empty)


def test_evaluate_quiz_metrics_perfect_output():
    case = EvalCase(
        case_id="c1", user_input="Python", question_count=3, difficulty="medium"
    )
    metrics = evaluate_quiz_metrics(case, make_perfect_output("medium"))

    assert metrics.question_count_actual == 3
    assert metrics.question_count_match is True
    assert metrics.format_rule_pass_rate == 1.0
    assert metrics.difficulty_match_rate == 1.0
    assert metrics.duplicate_stem_rate == 0.0
    assert metrics.empty_field_count == 0
    assert metrics.type_distribution == {"judge": 1, "multiple": 1, "single": 1}
    assert metrics.difficulty_distribution == {"medium": 3}


def test_evaluate_quiz_metrics_mixed_difficulty_always_valid():
    case = EvalCase(
        case_id="c1", user_input="Python", question_count=3, difficulty="mixed"
    )
    output = make_perfect_output("easy")
    output.questions[1].difficulty = "medium"
    output.questions[2].difficulty = "hard"
    metrics = evaluate_quiz_metrics(case, output)
    assert metrics.difficulty_match_rate == 1.0
    assert metrics.difficulty_distribution == {"easy": 1, "hard": 1, "medium": 1}


def test_evaluate_quiz_metrics_detects_rule_and_quality_issues():
    case = EvalCase(
        case_id="c2", user_input="Redis", question_count=5, difficulty="medium"
    )
    output = QuizOutput(
        title=" ",
        summary="摘要",
        questions=[
            # 单选题给了两个答案，且题干会与 q2 重复（大小写/空白归一化后）
            make_question(
                id="q1",
                type="single",
                stem="Same Stem",
                answer=["A", "B"],
                explanation=" ",
                difficulty="medium",
            ),
            # 规则合法但难度不匹配，题干与 q1 重复
            make_question(
                id="q2",
                type="single",
                stem="  same   stem ",
                answer=["A"],
                difficulty="hard",
            ),
            # 多选题只有一个答案，知识点为空
            make_question(
                id="q3",
                type="multiple",
                stem="Different",
                answer=["A"],
                knowledge_point=" ",
                difficulty="hard",
            ),
        ],
    )
    metrics = evaluate_quiz_metrics(case, output)

    assert metrics.question_count_actual == 3
    assert metrics.question_count_match is False
    assert metrics.format_rule_pass_rate == pytest.approx(1 / 3, abs=1e-4)
    assert metrics.difficulty_match_rate == pytest.approx(1 / 3, abs=1e-4)
    assert metrics.duplicate_stem_rate == pytest.approx(1 / 3, abs=1e-4)
    assert metrics.empty_field_count == 3  # title + q1.explanation + q3.knowledge_point
    assert metrics.type_distribution == {"multiple": 1, "single": 2}
    assert metrics.difficulty_distribution == {"hard": 2, "medium": 1}


def test_aggregate_records_counts_failures_and_tokens():
    case = EvalCase(case_id="c1", user_input="Python", question_count=3, difficulty="medium")
    success_metrics = evaluate_quiz_metrics(case, make_perfect_output("medium"))
    records = [
        CaseEvalRecord(
            case=case,
            prompt_version="v1",
            success=True,
            metrics=success_metrics,
            latency_ms=100.0,
            prompt_tokens=10,
            completion_tokens=20,
            total_tokens=30,
        ),
        CaseEvalRecord(
            case=case,
            prompt_version="v1",
            success=False,
            error_type="LLMProviderTimeoutError",
            error_message="timeout",
            latency_ms=300.0,
        ),
    ]
    aggregate = aggregate_records(records)
    assert aggregate.total_cases == 2
    assert aggregate.success_count == 1
    assert aggregate.success_rate == 0.5
    assert aggregate.question_count_match_rate == 1.0
    assert aggregate.avg_format_rule_pass_rate == 1.0
    assert aggregate.avg_latency_ms == 200.0
    assert aggregate.total_tokens == 30
    assert aggregate.avg_total_tokens == 30.0
    assert aggregate.error_types == {"LLMProviderTimeoutError": 1}
    assert aggregate.type_distribution == {"judge": 1, "multiple": 1, "single": 1}


async def test_evaluate_quiz_versions_with_fake_generate():
    cases = [
        EvalCase(case_id="ok", user_input="Python", question_count=3, difficulty="medium"),
        EvalCase(case_id="fail", user_input="Redis", question_count=3, difficulty="easy"),
    ]

    async def fake_generate(case, version):
        if case.case_id == "fail" and version == "v2":
            raise RuntimeError("boom")
        output = make_perfect_output(case.difficulty)
        output.questions = output.questions[: case.question_count]
        if case.difficulty == "easy":
            for question in output.questions:
                question.difficulty = "easy"
        return output, make_fake_meta(prompt_version=version)

    report = await evaluate_quiz_versions(
        versions=["v1", "v2"],
        cases=cases,
        provider="deepseek",
        model="deepseek-chat",
        temperature=0.2,
        dataset="evals/test.jsonl",
        generate_fn=fake_generate,
    )

    assert report.provider == "deepseek"
    assert report.model == "deepseek-chat"
    assert report.temperature == 0.2
    assert report.dataset == "evals/test.jsonl"
    assert [item.version for item in report.versions] == ["v1", "v2"]

    v1, v2 = report.versions
    assert v1.aggregate.success_rate == 1.0
    assert v1.aggregate.question_count_match_rate == 1.0
    assert v1.aggregate.total_tokens == 60
    assert v2.aggregate.success_rate == 0.5
    assert v2.aggregate.error_types == {"RuntimeError": 1}
    assert v2.records[1].error_message == "boom"

    markdown = render_markdown_report(report)
    assert "# Prompt 评测报告" in markdown
    assert "`v1`" in markdown and "`v2`" in markdown
    assert "## 版本汇总" in markdown
    assert "## 逐样例结果" in markdown
    assert "RuntimeError: boom" in markdown


async def test_evaluate_quiz_versions_validates_inputs():
    case = EvalCase(case_id="c1", user_input="Python", question_count=3)
    with pytest.raises(ValueError, match="仅支持"):
        await evaluate_quiz_versions(
            prompt_id="other", versions=["v1"], cases=[case], provider="p", model="m"
        )
    with pytest.raises(ValueError, match="至少需要指定"):
        await evaluate_quiz_versions(
            versions=[], cases=[case], provider="p", model="m"
        )
    with pytest.raises(ValueError, match="未注册"):
        await evaluate_quiz_versions(
            versions=["v404"], cases=[case], provider="p", model="m"
        )


class FakeRawMessage:
    def __init__(self) -> None:
        self.content = ""
        self.tool_calls = [
            {"name": "QuizOutput", "args": {"questions": []}, "id": "call_1"}
        ]
        self.usage_metadata = {
            "input_tokens": 11,
            "output_tokens": 7,
            "total_tokens": 18,
        }
        self.response_metadata = {
            "finish_reason": "tool_calls",
            "request_id": "req-parse-1",
        }


async def test_run_llm_call_attaches_meta_and_raw_response_on_parse_error():
    async def fake_call():
        return {
            "raw": FakeRawMessage(),
            "parsed": None,
            "parsing_error": ValueError("missing field title"),
        }

    with pytest.raises(LLMProviderResponseParseError) as exc_info:
        await run_llm_call(
            provider="deepseek",
            model="deepseek-chat",
            call=fake_call,
            temperature=0.4,
            operation="eval_test",
            prompt_id="quiz_generate",
            prompt_version="v1",
            scenario="quiz_generate",
        )

    error = exc_info.value
    assert error.raw_error is not None
    assert "missing field title" in error.raw_error
    assert error.raw_response is not None
    assert "QuizOutput" in error.raw_response
    assert "call_1" in error.raw_response
    assert error.call_meta is not None
    assert error.call_meta.prompt_id == "quiz_generate"
    assert error.call_meta.prompt_version == "v1"
    assert error.call_meta.usage is not None
    assert error.call_meta.usage.total_tokens == 18
    assert error.call_meta.request_id == "req-parse-1"
    assert error.call_meta.latency_ms >= 0


async def test_run_llm_call_attaches_meta_when_call_raises():
    async def fake_call():
        raise ValueError("plain failure")

    with pytest.raises(LLMProviderError) as exc_info:
        await run_llm_call(
            provider="deepseek",
            model="deepseek-chat",
            call=fake_call,
            operation="eval_test",
        )

    error = exc_info.value
    assert error.raw_error == "plain failure"
    assert error.raw_response is None
    assert error.call_meta is not None
    assert error.call_meta.latency_ms >= 0


async def test_evaluate_quiz_versions_keeps_failure_meta_and_captures_raw():
    case = EvalCase(
        case_id="bad", user_input="Python", question_count=3, difficulty="medium"
    )

    async def fake_generate(case, version):
        meta = make_fake_meta(
            prompt_version=version,
            latency_ms=321.0,
            request_id="req-fail-1",
        )
        raise LLMProviderResponseParseError(
            provider="deepseek",
            model="deepseek-chat",
            raw_error="missing field title",
            request_id="req-fail-1",
            call_meta=meta,
            raw_response='{"tool_calls":[{"args":{}}]}',
        )

    report = await evaluate_quiz_versions(
        versions=["v1"],
        cases=[case],
        provider="deepseek",
        model="deepseek-chat",
        generate_fn=fake_generate,
        capture_failures=True,
    )
    record = report.versions[0].records[0]
    assert record.success is False
    assert record.error_type == "LLMProviderResponseParseError"
    assert record.error_message == "大模型响应解析失败"
    assert record.raw_error == "missing field title"
    assert record.request_id == "req-fail-1"
    assert record.latency_ms == 321.0
    assert record.total_tokens == 30
    assert report.versions[0].aggregate.avg_latency_ms == 321.0
    assert report.versions[0].aggregate.total_tokens == 30

    assert len(report.failure_debug) == 1
    debug = report.failure_debug[0]
    assert debug.case_id == "bad"
    assert debug.raw_response == '{"tool_calls":[{"args":{}}]}'
    # 普通报告序列化不包含 failure_debug / raw_response
    assert "failure_debug" not in report.model_dump()
    markdown = render_markdown_report(report)
    assert "## 失败详情" in markdown
    assert "raw_error：missing field title" in markdown
    assert "request_id：req-fail-1" in markdown
    assert '{"tool_calls"' not in markdown

    report_without_capture = await evaluate_quiz_versions(
        versions=["v1"],
        cases=[case],
        provider="deepseek",
        model="deepseek-chat",
        generate_fn=fake_generate,
        capture_failures=False,
    )
    assert report_without_capture.failure_debug == []
    assert report_without_capture.versions[0].records[0].latency_ms == 321.0


def test_cli_parser_accepts_capture_failures():
    args = build_parser().parse_args(["--versions", "v1", "--capture-failures"])
    assert args.versions == ["v1"]
    assert args.capture_failures is True


async def test_cli_writes_failure_debug_to_separate_file(tmp_path: Path, monkeypatch):
    from app.eval import cli as eval_cli
    from app.eval.schemas import (
        EvaluationReport,
        FailureDebugRecord,
        VersionEvaluationReport,
    )

    case = EvalCase(
        case_id="bad", user_input="Python", question_count=3, difficulty="medium"
    )
    record = CaseEvalRecord(
        case=case,
        prompt_version="v1",
        success=False,
        error_type="LLMProviderResponseParseError",
        error_message="大模型响应解析失败",
        raw_error="missing field title",
        request_id="req-fail-1",
        latency_ms=321.0,
        total_tokens=30,
    )
    report = EvaluationReport(
        prompt_id="quiz_generate",
        provider="deepseek",
        model="deepseek-chat",
        temperature=0.4,
        dataset="evals/demo.jsonl",
        versions=[
            VersionEvaluationReport(
                prompt_id="quiz_generate",
                version="v1",
                provider="deepseek",
                model="deepseek-chat",
                temperature=0.4,
                dataset="evals/demo.jsonl",
                records=[record],
                aggregate=aggregate_records([record]),
            )
        ],
        failure_debug=[
            FailureDebugRecord(
                case_id="bad",
                prompt_version="v1",
                error_type="LLMProviderResponseParseError",
                error_message="大模型响应解析失败",
                raw_error="missing field title",
                raw_response="RAW_RESPONSE_SENTINEL",
                request_id="req-fail-1",
                latency_ms=321.0,
                total_tokens=30,
            )
        ],
    )

    async def fake_evaluate(**kwargs):
        return report

    monkeypatch.setattr(eval_cli, "evaluate_quiz_versions", fake_evaluate)
    monkeypatch.setattr(eval_cli, "load_eval_cases", lambda path: [case])

    args = eval_cli.build_parser().parse_args(
        [
            "--versions",
            "v1",
            "--provider",
            "deepseek",
            "--model",
            "deepseek-chat",
            "--output-dir",
            str(tmp_path),
            "--capture-failures",
        ]
    )
    assert await eval_cli.run_from_args(args) == 0

    report_json = next(tmp_path.glob("*_eval_*.json"))
    debug_json = next(tmp_path.glob("*_failures_*.json"))
    assert "RAW_RESPONSE_SENTINEL" not in report_json.read_text(encoding="utf-8")
    debug_payload = json.loads(debug_json.read_text(encoding="utf-8"))
    assert debug_payload[0]["raw_response"] == "RAW_RESPONSE_SENTINEL"
    assert debug_payload[0]["raw_error"] == "missing field title"


async def test_generate_quiz_with_meta_accepts_eval_overrides(monkeypatch):
    output = make_perfect_output("medium")
    captured: dict = {}
    real_get_prompt = quiz_llm.prompt_service.get_prompt

    def fake_get_prompt(prompt_id, version=None):
        captured["prompt_call"] = (prompt_id, version)
        return real_get_prompt(prompt_id, version=version)

    async def fake_structured(prompt_value):
        return {"raw": {"usage": {}}, "parsed": output, "parsing_error": None}

    class FakeModel:
        def with_structured_output(self, schema, **kwargs):
            return RunnableLambda(fake_structured)

    def fake_create_chat_model(**kwargs):
        captured["factory_kwargs"] = kwargs
        return FakeModel()

    monkeypatch.setattr(quiz_llm.prompt_service, "get_prompt", fake_get_prompt)
    monkeypatch.setattr(quiz_llm, "create_chat_model", fake_create_chat_model)

    result, meta = await quiz_llm.generate_quiz_with_meta(
        user_input="Python 函数",
        question_count=3,
        difficulty="medium",
        prompt_version="v1",
        provider="qwen",
        model="qwen-plus",
        temperature=0.1,
    )

    assert result is output
    assert captured["prompt_call"] == ("quiz_generate", "v1")
    assert captured["factory_kwargs"] == {
        "provider": "qwen",
        "model": "qwen-plus",
        "temperature": 0.1,
    }
    assert meta.provider == "qwen"
    assert meta.model == "qwen-plus"
    assert meta.prompt_id == "quiz_generate"
    assert meta.prompt_version == "v1"
    assert meta.scenario == "quiz_generate"

"""T06 基础评测的确定性指标计算。

何时调用：``evaluate_quiz_versions`` 每拿到一条 LLM 结构化输出后调用
``evaluate_quiz_metrics``；一个版本全部样例跑完后调用 ``aggregate_records``
生成聚合指标。不调用 LLM、不访问数据库，便于单测直接覆盖。
"""

from __future__ import annotations

from collections import Counter

from app.eval.schemas import (
    CaseEvalRecord,
    CaseMetrics,
    EvalCase,
    VersionAggregate,
)
from app.modules.quiz.llm_output_schemas import QuizOutput
from app.modules.quiz.schemas import Question

ALLOWED_DIFFICULTIES = {"easy", "medium", "hard"}


def _is_blank(value: str | None) -> bool:
    return value is None or not value.strip()


def _check_question_rule(question: Question) -> bool:
    """校验单题答案与选项规则：
    - 题干/讲解/知识点非空，选项 key/text 非空且 key 不重复；
    - 答案非空、不重复且都在选项 key 中；
    - single 恰好 1 个答案，multiple 至少 2 个答案，judge 固定 A/B 且单选。
    """
    if _is_blank(question.stem) or _is_blank(question.explanation):
        return False
    if _is_blank(question.knowledge_point):
        return False
    if not question.options:
        return False

    option_keys = [option.key.strip() for option in question.options]
    if any(_is_blank(option.key) or _is_blank(option.text) for option in question.options):
        return False
    if len(option_keys) != len(set(option_keys)):
        return False

    answers = [answer.strip() for answer in question.answer]
    if not answers or any(not answer for answer in answers):
        return False
    if len(answers) != len(set(answers)):
        return False
    if not set(answers).issubset(set(option_keys)):
        return False

    if question.type == "single":
        return len(answers) == 1
    if question.type == "multiple":
        return len(answers) >= 2
    if question.type == "judge":
        return set(option_keys) == {"A", "B"} and len(answers) == 1
    return False


def _count_empty_fields(output: QuizOutput) -> int:
    """统计输出中空文本字段数量（不改变内容，仅用于展示生成质量问题）。"""
    count = 0
    if _is_blank(output.title):
        count += 1
    if _is_blank(output.summary):
        count += 1
    for question in output.questions:
        if _is_blank(question.stem):
            count += 1
        if _is_blank(question.explanation):
            count += 1
        if _is_blank(question.knowledge_point):
            count += 1
        for option in question.options:
            if _is_blank(option.key):
                count += 1
            if _is_blank(option.text):
                count += 1
    return count


def _normalize_stem(stem: str) -> str:
    return " ".join(stem.strip().lower().split())


def evaluate_quiz_metrics(case: EvalCase, output: QuizOutput) -> CaseMetrics:
    """对单条成功出题结果计算基础指标。

    何时调用：评测运行器在 LLM 返回 ``QuizOutput`` 后立即调用；
    业务线上请求不会调用，避免给正常出题增加额外开销。
    """
    questions = output.questions
    total = len(questions)

    type_counts = Counter(question.type for question in questions)
    difficulty_counts = Counter(question.difficulty for question in questions)

    if total == 0:
        rule_pass_rate = 0.0
        difficulty_match_rate = 0.0
        duplicate_rate = 0.0
    else:
        rule_pass_count = sum(1 for question in questions if _check_question_rule(question))
        rule_pass_rate = rule_pass_count / total

        if case.difficulty == "mixed":
            # mixed 模式下允许三种难度混合，检查所有题目难度值均合法（Schema 已约束）
            matched = sum(
                1 for question in questions if question.difficulty in ALLOWED_DIFFICULTIES
            )
        else:
            matched = sum(
                1 for question in questions if question.difficulty == case.difficulty
            )
        difficulty_match_rate = matched / total

        normalized_stems = [_normalize_stem(question.stem) for question in questions]
        duplicate_count = total - len(set(normalized_stems))
        duplicate_rate = duplicate_count / total

    return CaseMetrics(
        question_count_actual=total,
        question_count_match=total == case.question_count,
        format_rule_pass_rate=round(rule_pass_rate, 4),
        difficulty_match_rate=round(difficulty_match_rate, 4),
        duplicate_stem_rate=round(duplicate_rate, 4),
        empty_field_count=_count_empty_fields(output),
        type_distribution=dict(sorted(type_counts.items())),
        difficulty_distribution=dict(sorted(difficulty_counts.items())),
    )


def _average(values: list[float]) -> float:
    return round(sum(values) / len(values), 4) if values else 0.0


def _sum_optional(values: list[int | None]) -> int | None:
    present = [value for value in values if value is not None]
    return sum(present) if present else None


def aggregate_records(records: list[CaseEvalRecord]) -> VersionAggregate:
    """聚合单个版本的全部样例记录。

    何时调用：``evaluate_quiz_versions`` 完成该版本全部样例（含失败样例）后调用；
    内容指标只统计成功样例，成功率与错误类型覆盖全部样例。
    """
    total_cases = len(records)
    success_records = [record for record in records if record.success and record.metrics]
    success_count = len(success_records)
    success_rate = round(success_count / total_cases, 4) if total_cases else 0.0

    metrics = [record.metrics for record in success_records if record.metrics is not None]
    question_count_match_rate = _average(
        [1.0 if item.question_count_match else 0.0 for item in metrics]
    )
    avg_rule_rate = _average([item.format_rule_pass_rate for item in metrics])
    avg_difficulty_rate = _average([item.difficulty_match_rate for item in metrics])
    avg_duplicate_rate = _average([item.duplicate_stem_rate for item in metrics])
    total_empty_fields = sum(item.empty_field_count for item in metrics)

    latencies = [record.latency_ms for record in records if record.latency_ms is not None]
    avg_latency = round(sum(latencies) / len(latencies), 2) if latencies else None

    total_prompt_tokens = _sum_optional([record.prompt_tokens for record in records])
    total_completion_tokens = _sum_optional(
        [record.completion_tokens for record in records]
    )
    total_tokens = _sum_optional([record.total_tokens for record in records])
    token_values = [record.total_tokens for record in records if record.total_tokens is not None]
    avg_total_tokens = round(sum(token_values) / len(token_values), 2) if token_values else None

    error_types: Counter[str] = Counter()
    for record in records:
        if not record.success:
            error_types[record.error_type or "UnknownError"] += 1

    type_distribution: Counter[str] = Counter()
    difficulty_distribution: Counter[str] = Counter()
    for item in metrics:
        type_distribution.update(item.type_distribution)
        difficulty_distribution.update(item.difficulty_distribution)

    return VersionAggregate(
        total_cases=total_cases,
        success_count=success_count,
        success_rate=success_rate,
        question_count_match_rate=question_count_match_rate,
        avg_format_rule_pass_rate=avg_rule_rate,
        avg_difficulty_match_rate=avg_difficulty_rate,
        avg_duplicate_stem_rate=avg_duplicate_rate,
        total_empty_fields=total_empty_fields,
        avg_latency_ms=avg_latency,
        total_prompt_tokens=total_prompt_tokens,
        total_completion_tokens=total_completion_tokens,
        total_tokens=total_tokens,
        avg_total_tokens=avg_total_tokens,
        error_types=dict(sorted(error_types.items())),
        type_distribution=dict(sorted(type_distribution.items())),
        difficulty_distribution=dict(sorted(difficulty_distribution.items())),
    )

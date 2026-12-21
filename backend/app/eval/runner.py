"""Quiz Prompt 离线评测运行器。

何时调用：仅由评测 CLI（``python -m app.eval.cli``）与测试调用；
不在应用启动或线上请求链路中执行。线上业务仍走 ``generate_quiz``，
本模块通过 ``generate_quiz_with_meta`` 复用同一套 Prompt 渲染与结构化输出链路。
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from pathlib import Path

from app.core.logging import get_logger
from app.eval.metrics import aggregate_records, evaluate_quiz_metrics
from app.eval.schemas import (
    CaseEvalRecord,
    EvalCase,
    EvaluationReport,
    FailureDebugRecord,
    VersionEvaluationReport,
)
from app.llm import LLMCallMeta
from app.modules.quiz.llm import generate_quiz_with_meta
from app.modules.quiz.llm_output_schemas import QuizOutput
from app.prompts.service import prompt_service

logger = get_logger(__name__)

# backend/app/eval/runner.py -> parents[2] = backend/
DEFAULT_DATASET_PATH = (
    Path(__file__).resolve().parents[2] / "evals" / "quiz_generate" / "cases.jsonl"
)
SUPPORTED_PROMPT_ID = "quiz_generate"

GenerateQuizFn = Callable[[EvalCase, str], Awaitable[tuple[QuizOutput, LLMCallMeta]]]


def load_eval_cases(path: Path) -> list[EvalCase]:
    """从 JSONL 文件加载评测样例。

    何时调用：评测 CLI 启动、开始调用 LLM 之前加载固定数据集；
    测试可传入临时 JSONL 文件验证加载与校验逻辑。
    """
    cases: list[EvalCase] = []
    seen_ids: set[str] = set()
    with path.open("r", encoding="utf-8") as file:
        for line_no, raw_line in enumerate(file, start=1):
            line = raw_line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
                case = EvalCase.model_validate(payload)
            except Exception as exc:  # noqa: BLE001 - 统一转成带行号的配置错误
                raise ValueError(f"评测样例第 {line_no} 行格式错误：{exc}") from exc
            if case.case_id in seen_ids:
                raise ValueError(f"评测样例 case_id 重复：{case.case_id}")
            seen_ids.add(case.case_id)
            cases.append(case)

    if not cases:
        raise ValueError(f"评测样例文件为空：{path}")
    return cases


def _error_summary(exc: Exception) -> str:
    """失败信息只保留可读摘要并限制长度，避免评测报告过大。"""
    message = getattr(exc, "message", None) or str(exc) or type(exc).__name__
    return message[:500]


def _raw_error_summary(exc: Exception) -> str | None:
    """保留异常上的排查细节摘要（截断），不包含完整原始响应正文。"""
    raw_error = getattr(exc, "raw_error", None)
    if not raw_error:
        return None
    return str(raw_error)[:500]


async def evaluate_quiz_versions(
    *,
    versions: list[str],
    cases: list[EvalCase],
    provider: str,
    model: str,
    temperature: float = 0.4,
    dataset: str = "",
    prompt_id: str = SUPPORTED_PROMPT_ID,
    generate_fn: GenerateQuizFn | None = None,
    capture_failures: bool = False,
) -> EvaluationReport:
    """按版本依次跑完同一批评测样例并返回聚合报告。

    何时调用：
    - 评测 CLI 加载完样例与模型配置后调用；
    - 测试通过注入 ``generate_fn`` 使用假数据调用，不触发真实 LLM 请求。

    单个样例失败不会中断整批评测，而是记录为失败记录参与成功率与错误类型统计。
    capture_failures=True 时额外收集失败原始响应到 report.failure_debug（该字段不进入普通报告序列化）。
    """
    if prompt_id != SUPPORTED_PROMPT_ID:
        raise ValueError(f"当前评测器仅支持 prompt_id={SUPPORTED_PROMPT_ID}")
    if not versions:
        raise ValueError("至少需要指定一个 Prompt 版本")

    # 何时调用：使用真实 LLM 评测前，先确认所有版本都已注册，避免跑到一半才发现版本不存在。
    # 注入 generate_fn 的测试/扩展场景由注入函数自行决定版本来源，不做注册表预检。
    if generate_fn is None:
        for version in versions:
            try:
                prompt_service.get_prompt(prompt_id, version=version)
            except KeyError as exc:
                raise ValueError(f"Prompt 版本未注册：{prompt_id}@{version}") from exc

    version_reports: list[VersionEvaluationReport] = []
    failure_debug_records: list[FailureDebugRecord] = []
    for version in versions:
        records: list[CaseEvalRecord] = []
        for case in cases:
            # 何时调用：每个版本 × 每条样例执行一次真实调用或注入的假调用。
            try:
                if generate_fn is None:
                    output, meta = await generate_quiz_with_meta(
                        user_input=case.user_input,
                        question_count=case.question_count,
                        difficulty=case.difficulty,
                        prompt_version=version,
                        provider=provider,
                        model=model,
                        temperature=temperature,
                    )
                else:
                    output, meta = await generate_fn(case, version)
                metrics = evaluate_quiz_metrics(case, output)
                usage = meta.usage
                record = CaseEvalRecord(
                    case=case,
                    prompt_version=version,
                    success=True,
                    metrics=metrics,
                    request_id=meta.request_id,
                    latency_ms=meta.latency_ms,
                    prompt_tokens=usage.prompt_tokens if usage else None,
                    completion_tokens=usage.completion_tokens if usage else None,
                    total_tokens=usage.total_tokens if usage else None,
                    finish_reason=meta.finish_reason,
                )
            except Exception as exc:  # noqa: BLE001 - 单条失败需要记录后继续评测
                logger.warning(
                    "评测样例失败：version=%s case_id=%s type=%s",
                    version,
                    case.case_id,
                    type(exc).__name__,
                )
                # 何时调用：失败分支尽量取回 run_llm_call 附加的调用元数据/raw_error 摘要，
                # 使报告仍保留失败耗时、token、request_id；不包含原始响应正文。
                error_message = _error_summary(exc)
                raw_error = _raw_error_summary(exc)
                meta = getattr(exc, "call_meta", None)
                usage = meta.usage if meta is not None else None
                request_id = (
                    (meta.request_id if meta is not None else None)
                    or getattr(exc, "request_id", None)
                )
                latency_ms = meta.latency_ms if meta is not None else None
                record = CaseEvalRecord(
                    case=case,
                    prompt_version=version,
                    success=False,
                    error_type=type(exc).__name__,
                    error_message=error_message,
                    raw_error=raw_error,
                    request_id=request_id,
                    latency_ms=latency_ms,
                    prompt_tokens=usage.prompt_tokens if usage else None,
                    completion_tokens=usage.completion_tokens if usage else None,
                    total_tokens=usage.total_tokens if usage else None,
                    finish_reason=meta.finish_reason if meta is not None else None,
                )
                # 何时调用：仅显式开启 --capture-failures 时收集失败原始响应，
                # 交给 CLI 写入独立调试文件；普通报告不包含该内容。
                if capture_failures:
                    raw_response = getattr(exc, "raw_response", None)
                    failure_debug_records.append(
                        FailureDebugRecord(
                            case_id=case.case_id,
                            prompt_version=version,
                            error_type=record.error_type,
                            error_message=error_message,
                            raw_error=raw_error,
                            raw_response=(
                                str(raw_response)[:5000] if raw_response else None
                            ),
                            request_id=request_id,
                            latency_ms=latency_ms,
                            prompt_tokens=record.prompt_tokens,
                            completion_tokens=record.completion_tokens,
                            total_tokens=record.total_tokens,
                            finish_reason=record.finish_reason,
                        )
                    )
            records.append(record)

        # 何时调用：一个版本的全部样例执行完成后，聚合该版本指标并写入报告。
        aggregate = aggregate_records(records)
        version_reports.append(
            VersionEvaluationReport(
                prompt_id=prompt_id,
                version=version,
                provider=provider,
                model=model,
                temperature=temperature,
                dataset=dataset,
                records=records,
                aggregate=aggregate,
            )
        )

    return EvaluationReport(
        prompt_id=prompt_id,
        provider=provider,
        model=model,
        temperature=temperature,
        dataset=dataset,
        versions=version_reports,
        failure_debug=failure_debug_records,
    )

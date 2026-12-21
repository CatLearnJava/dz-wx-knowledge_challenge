"""T06 Prompt 离线评测包。

何时调用：仅由评测 CLI（``python -m app.eval.cli``）与测试导入；
应用启动、HTTP 请求处理链路不会导入本包，也不参与线上业务。
"""

from app.eval.metrics import aggregate_records, evaluate_quiz_metrics
from app.eval.report import render_markdown_report
from app.eval.runner import (
    DEFAULT_DATASET_PATH,
    evaluate_quiz_versions,
    load_eval_cases,
)
from app.eval.schemas import (
    CaseEvalRecord,
    CaseMetrics,
    EvalCase,
    EvaluationReport,
    FailureDebugRecord,
    VersionAggregate,
    VersionEvaluationReport,
)

__all__ = [
    "DEFAULT_DATASET_PATH",
    "EvalCase",
    "CaseMetrics",
    "CaseEvalRecord",
    "FailureDebugRecord",
    "VersionAggregate",
    "VersionEvaluationReport",
    "EvaluationReport",
    "load_eval_cases",
    "evaluate_quiz_versions",
    "evaluate_quiz_metrics",
    "aggregate_records",
    "render_markdown_report",
]

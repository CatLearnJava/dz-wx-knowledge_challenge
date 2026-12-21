"""Prompt 离线评测的数据模型。

何时调用：评测 CLI 加载样例、执行评测、汇总结果与输出报告时使用；
不参与线上 HTTP 响应序列化。
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Difficulty = Literal["easy", "medium", "hard", "mixed"]


class EvalCase(BaseModel):
    """单条评测样例：模拟一次出题请求的输入条件。"""

    case_id: str = Field(min_length=1, description="样例唯一标识")
    user_input: str = Field(min_length=1, max_length=2000, description="学习内容输入")
    question_count: int = Field(default=5, ge=3, le=10, description="期望题目数量")
    difficulty: Difficulty = Field(default="mixed", description="期望难度")


class CaseMetrics(BaseModel):
    """单条样例成功产出题目后的自动检查指标。"""

    question_count_actual: int = Field(description="实际生成题目数")
    question_count_match: bool = Field(description="题目数量是否与请求一致")
    format_rule_pass_rate: float = Field(
        ge=0.0, le=1.0, description="题目格式规则通过率（答案/选项类型规则与非空检查）"
    )
    difficulty_match_rate: float = Field(
        ge=0.0, le=1.0,
        description="难度匹配率；mixed 模式下为难度值均合法的题目占比",
    )
    duplicate_stem_rate: float = Field(
        ge=0.0, le=1.0, description="题干重复率（重复题干数 / 总题数）"
    )
    empty_field_count: int = Field(ge=0, description="标题/摘要/题干/选项/讲解/知识点空字段总数")
    type_distribution: dict[str, int] = Field(
        default_factory=dict, description="题型分布"
    )
    difficulty_distribution: dict[str, int] = Field(
        default_factory=dict, description="难度分布"
    )


class CaseEvalRecord(BaseModel):
    """单条样例在某个 Prompt 版本下的一次评测记录。"""

    case: EvalCase
    prompt_version: str
    success: bool
    metrics: CaseMetrics | None = None
    error_type: str | None = None
    error_message: str | None = None
    raw_error: str | None = Field(
        default=None, description="失败排查细节摘要（截断，不包含完整原始响应）"
    )
    request_id: str | None = Field(default=None, description="上游请求 ID（可获取时）")
    latency_ms: float | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    finish_reason: str | None = None


class FailureDebugRecord(BaseModel):
    """显式开启 --capture-failures 时的失败调试记录（写入独立调试文件）。"""

    case_id: str
    prompt_version: str
    error_type: str | None = None
    error_message: str | None = None
    raw_error: str | None = None
    raw_response: str | None = Field(
        default=None, description="截断后的原始模型响应，仅用于本地失败排查"
    )
    request_id: str | None = None
    latency_ms: float | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    finish_reason: str | None = None


class VersionAggregate(BaseModel):
    """单个 Prompt 版本在所有样例上的聚合指标。"""

    total_cases: int
    success_count: int
    success_rate: float
    question_count_match_rate: float
    avg_format_rule_pass_rate: float
    avg_difficulty_match_rate: float
    avg_duplicate_stem_rate: float
    total_empty_fields: int
    avg_latency_ms: float | None = None
    total_prompt_tokens: int | None = None
    total_completion_tokens: int | None = None
    total_tokens: int | None = None
    avg_total_tokens: float | None = None
    error_types: dict[str, int] = Field(default_factory=dict)
    type_distribution: dict[str, int] = Field(default_factory=dict)
    difficulty_distribution: dict[str, int] = Field(default_factory=dict)


class VersionEvaluationReport(BaseModel):
    """单个 Prompt 版本的评测报告。"""

    prompt_id: str
    version: str
    provider: str
    model: str
    temperature: float
    dataset: str
    records: list[CaseEvalRecord]
    aggregate: VersionAggregate


class EvaluationReport(BaseModel):
    """一次多版本评测的完整报告。"""

    prompt_id: str
    provider: str
    model: str
    temperature: float
    dataset: str
    versions: list[VersionEvaluationReport]
    # 何时使用：开启失败抓取时由运行器填充、CLI 写入独立调试文件；
    # exclude=True 保证普通 JSON/Markdown 报告不包含原始响应正文。
    failure_debug: list[FailureDebugRecord] = Field(default_factory=list, exclude=True)

"""评测报告渲染：将 EvaluationReport 转为可读的 Markdown 对比报告。

何时调用：评测 CLI 拿到完整 ``EvaluationReport`` 后调用 ``render_markdown_report``
输出到终端并可选落盘；单元测试可直接传入构造好的报告验证表格内容。
"""

from __future__ import annotations

from app.eval.schemas import EvaluationReport, VersionEvaluationReport


def _percent(value: float) -> str:
    return f"{value * 100:.1f}%"


def _optional_number(value: float | int | None, suffix: str = "") -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.2f}{suffix}"
    return f"{value}{suffix}"


def _distribution_text(distribution: dict[str, int]) -> str:
    if not distribution:
        return "-"
    return ", ".join(f"{key}:{value}" for key, value in distribution.items())


def _summary_rows(versions: list[VersionEvaluationReport]) -> list[tuple[str, list[str]]]:
    """构造版本汇总对比表的行：第一列指标名，后续每列对应一个版本。"""
    rows: list[tuple[str, list[str]]] = []
    aggregates = [item.aggregate for item in versions]

    rows.append(("样例数", [str(item.total_cases) for item in aggregates]))
    rows.append(("成功数", [str(item.success_count) for item in aggregates]))
    rows.append(("成功率", [_percent(item.success_rate) for item in aggregates]))
    rows.append(
        (
            "题量匹配率",
            [_percent(item.question_count_match_rate) for item in aggregates],
        )
    )
    rows.append(
        (
            "格式规则通过率",
            [_percent(item.avg_format_rule_pass_rate) for item in aggregates],
        )
    )
    rows.append(
        (
            "难度匹配率",
            [_percent(item.avg_difficulty_match_rate) for item in aggregates],
        )
    )
    rows.append(
        (
            "平均题干重复率",
            [_percent(item.avg_duplicate_stem_rate) for item in aggregates],
        )
    )
    rows.append(("空字段总数", [str(item.total_empty_fields) for item in aggregates]))
    rows.append(
        ("平均耗时(ms)", [_optional_number(item.avg_latency_ms) for item in aggregates])
    )
    rows.append(
        (
            "总 token",
            [_optional_number(item.total_tokens) for item in aggregates],
        )
    )
    rows.append(
        (
            "平均 token/样例",
            [_optional_number(item.avg_total_tokens) for item in aggregates],
        )
    )
    rows.append(
        (
            "题型分布",
            [_distribution_text(item.type_distribution) for item in aggregates],
        )
    )
    rows.append(
        (
            "难度分布",
            [_distribution_text(item.difficulty_distribution) for item in aggregates],
        )
    )
    rows.append(
        (
            "失败类型",
            [
                _distribution_text(item.error_types) if item.error_types else "-"
                for item in aggregates
            ],
        )
    )
    return rows


def render_markdown_report(report: EvaluationReport) -> str:
    """渲染 Markdown 格式的版本对比报告。

    何时调用：评测 CLI 完成全部版本评测后调用，用于终端展示；
    传入 ``--output-dir`` 时同一份文本会写入文件。
    """
    lines: list[str] = [
        "# Prompt 评测报告",
        "",
        f"- prompt_id: `{report.prompt_id}`",
        f"- provider: `{report.provider}`",
        f"- model: `{report.model}`",
        f"- temperature: `{report.temperature}`",
        f"- dataset: `{report.dataset}`",
        "",
        "## 版本汇总",
        "",
    ]

    headers = ["指标", *[f"`{item.version}`" for item in report.versions]]
    lines.append("| " + " | ".join(headers) + " |")
    lines.append("| " + " | ".join(["---"] * len(headers)) + " |")
    for metric_name, values in _summary_rows(report.versions):
        lines.append("| " + " | ".join([metric_name, *values]) + " |")

    lines.extend(
        [
            "",
            "## 逐样例结果",
            "",
            "| 版本 | case_id | 结果 | 实际题数 | 格式规则 | 难度匹配 | 题干重复率 | 空字段 | 耗时(ms) | token | 错误 |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )

    for version_report in report.versions:
        for record in version_report.records:
            if record.success and record.metrics:
                metrics = record.metrics
                row = [
                    version_report.version,
                    record.case.case_id,
                    "成功",
                    f"{metrics.question_count_actual}/{record.case.question_count}",
                    _percent(metrics.format_rule_pass_rate),
                    _percent(metrics.difficulty_match_rate),
                    _percent(metrics.duplicate_stem_rate),
                    str(metrics.empty_field_count),
                    _optional_number(record.latency_ms),
                    _optional_number(record.total_tokens),
                    "-",
                ]
            else:
                error_text = record.error_type or "Error"
                if record.error_message:
                    error_text = f"{error_text}: {record.error_message}"
                error_text = error_text.replace("|", "\\|").replace("\n", " ")
                row = [
                    version_report.version,
                    record.case.case_id,
                    "失败",
                    "-",
                    "-",
                    "-",
                    "-",
                    "-",
                    _optional_number(record.latency_ms),
                    _optional_number(record.total_tokens),
                    error_text,
                ]
            lines.append("| " + " | ".join(row) + " |")

    # 何时调用：存在失败样例时追加失败详情段落，展示 raw_error 摘要与 request_id；
    # 原始响应正文仅写入 --capture-failures 的独立调试文件，不进入普通报告。
    failures = [
        (version_report.version, record)
        for version_report in report.versions
        for record in version_report.records
        if not record.success
    ]
    if failures:
        lines.extend(["", "## 失败详情", ""])
        for version, record in failures:
            lines.append(
                f"- `{version}` / `{record.case.case_id}`："
                f"`{record.error_type or 'Error'}` {record.error_message or ''}".rstrip()
            )
            if record.raw_error:
                raw_error = record.raw_error.replace("\r", " ").replace("\n", " ")
                lines.append(f"  - raw_error：{raw_error}")
            if record.request_id:
                lines.append(f"  - request_id：{record.request_id}")
            if record.latency_ms is not None:
                lines.append(f"  - latency_ms：{record.latency_ms:.2f}")
            if record.total_tokens is not None:
                lines.append(f"  - total_tokens：{record.total_tokens}")

    return "\n".join(lines) + "\n"

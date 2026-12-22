"""报告 LLM 调用：经 Prompt 注册表渲染模板并做结构化输出（模型实例由统一模型工厂创建）。"""

from __future__ import annotations

import json

from app.core.logging import get_logger
from app.llm import LLMCallMeta, create_chat_model, resolve_llm_target, run_llm_call
from app.modules.quiz.schemas import AnswerRecord, Question
from app.modules.report.llm_output_schemas import ReportOutput
from app.prompts.renderer import render_prompt
from app.prompts.service import prompt_service

logger = get_logger(__name__)


async def generate_report_with_meta(
    topic: str,
    questions: list[Question],
    answer_records: list[AnswerRecord],
    score_summary: dict,
    *,
    prompt_version: str | None = None,
    provider: str | None = None,
    model: str | None = None,
    temperature: float = 0.5,
) -> tuple[ReportOutput, LLMCallMeta]:
    """调用 LLM 生成结构化复盘报告，并返回本次调用元数据。

    何时调用：
    - 业务报告生成（``generate_report``）内部调用，只取 ``ReportOutput``；
    - 需要固定模型条件/收集耗时与 token 指标的内部调用或后续评测显式传入覆盖参数。

    Prompt 由 ``prompt_service`` 按指定版本或当前生效版本渲染为 LangChain 消息；
    模型实例经 ``create_chat_model`` 工厂创建；``run_llm_call`` 负责耗时、
    异常归一化（``LLMProviderError``，安全文案 + raw_error）与调用元数据日志；
    解析失败由 service 统一包装为业务错误。
    """
    if provider is None or model is None:
        default_provider, default_model = resolve_llm_target()
        provider = provider or default_provider
        model = model or default_model

    # 何时调用：真正调用 LLM 之前，按指定版本或当前生效版本获取并渲染报告 Prompt
    prompt = prompt_service.get_prompt("report_generate", version=prompt_version)
    messages = render_prompt(
        prompt=prompt,
        variables={
            "topic": topic,
            "quiz_json": json.dumps(
                [q.model_dump() for q in questions], ensure_ascii=False
            ),
            "answer_records": json.dumps(
                [r.model_dump() for r in answer_records], ensure_ascii=False
            ),
            "score_summary": json.dumps(score_summary, ensure_ascii=False),
        },
    )
    # 显式指定 function_calling：DeepSeek 不支持默认的 json_schema 结构化输出；
    # include_raw=True 保留原始响应，便于提取 usage/finish_reason 并区分解析失败。
    structured_llm = create_chat_model(
        provider=provider, model=model, temperature=temperature
    ).with_structured_output(
        ReportOutput, method="function_calling", include_raw=True
    )
    call_result = await run_llm_call(
        provider=provider,
        model=model,
        call=lambda: structured_llm.ainvoke(messages),
        temperature=temperature,
        logger=logger,
        operation="report_generate",
        prompt_id=prompt.prompt_id,
        prompt_version=prompt.version,
        scenario=prompt.scenario.value,
    )
    result: ReportOutput = call_result.data

    logger.info("复盘报告 LLM 返回成功：薄弱知识点数=%s", len(result.weak_points))
    return result, call_result.meta


async def generate_report(
    topic: str,
    questions: list[Question],
    answer_records: list[AnswerRecord],
    score_summary: dict,
) -> ReportOutput:
    """调用 LLM 生成结构化复盘报告。

    何时调用：报告生成接口的 service 层在本地统计完成后调用；
    使用当前生效的 Prompt 版本与默认模型配置，不暴露版本参数给 HTTP 契约。
    """
    result, _ = await generate_report_with_meta(
        topic=topic,
        questions=questions,
        answer_records=answer_records,
        score_summary=score_summary,
    )
    return result

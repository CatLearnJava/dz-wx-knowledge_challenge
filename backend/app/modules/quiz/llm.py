"""出题 LLM 调用：经 Prompt 注册表渲染模板并做结构化输出（模型实例由统一模型工厂创建）。"""

from app.core.logging import get_logger
from app.llm import LLMCallMeta, create_chat_model, resolve_llm_target, run_llm_call
from app.modules.quiz.llm_output_schemas import QuizOutput
from app.prompts.renderer import render_prompt
from app.prompts.service import prompt_service

logger = get_logger(__name__)


def build_search_context_section(search_context: str) -> str:
    """把联网搜索参考资料渲染为 Prompt 片段；无资料时返回空串，保持与 v1 等价。"""
    context = (search_context or "").strip()
    if not context:
        return ""
    return f"\n联网搜索参考资料（请优先基于以下资料出题）：\n{context}"


async def generate_quiz_with_meta(
    user_input: str,
    question_count: int = 5,
    difficulty: str = "mixed",
    *,
    prompt_version: str | None = None,
    provider: str | None = None,
    model: str | None = None,
    temperature: float = 0.4,
    search_context: str = "",
) -> tuple[QuizOutput, LLMCallMeta]:
    """调用 LLM 生成结构化题目，并返回本次调用元数据。

    何时调用：
    - 业务出题（``generate_quiz``）内部调用，只取 ``QuizOutput``；
    - Prompt 离线评测脚本调用（T06 评测器），需要显式指定 ``prompt_version``、
      ``provider``、``model``、``temperature`` 以固定模型条件并收集耗时/token 指标。

    Prompt 由 ``prompt_service`` 按指定版本或当前生效版本渲染为 LangChain 消息；
    模型实例经 ``create_chat_model`` 工厂创建；``run_llm_call`` 负责耗时、
    异常归一化（``LLMProviderError``，安全文案 + raw_error）与调用元数据日志；
    解析失败由 service 统一包装为业务错误。
    """
    # 显式传入 provider/model 时（评测固定模型）不读取环境默认值；
    # 业务调用未传时仍走 resolve_llm_target 的默认解析逻辑。
    if provider is None or model is None:
        default_provider, default_model = resolve_llm_target()
        provider = provider or default_provider
        model = model or default_model

    # 何时调用：真正调用 LLM 之前，按指定版本（评测）或当前生效版本（业务）
    # 获取并渲染 Prompt；切换版本只需改注册表的生效版本配置或评测传参。
    prompt = prompt_service.get_prompt("quiz_generate", version=prompt_version)
    messages = render_prompt(
        prompt=prompt,
        variables={
            "user_input": user_input,
            "question_count": question_count,
            "difficulty": difficulty,
            "search_context_section": build_search_context_section(search_context),
        },
    )
    # 显式指定 function_calling：LangChain 默认的 json_schema 走 OpenAI Structured Outputs API，
    # DeepSeek 不支持；function_calling 走 OpenAI 兼容的工具调用协议。
    # include_raw=True 保留原始响应，便于提取 usage/finish_reason 并区分解析失败。
    structured_llm = create_chat_model(
        provider=provider, model=model, temperature=temperature
    ).with_structured_output(
        QuizOutput, method="function_calling", include_raw=True
    )
    call_result = await run_llm_call(
        provider=provider,
        model=model,
        call=lambda: structured_llm.ainvoke(messages),
        temperature=temperature,
        logger=logger,
        operation="quiz_generate",
        prompt_id=prompt.prompt_id,
        prompt_version=prompt.version,
        scenario=prompt.scenario.value,
    )
    result: QuizOutput = call_result.data

    logger.info("出题 LLM 返回成功：题目数=%s", len(result.questions))
    return result, call_result.meta


async def generate_quiz(
    user_input: str,
    question_count: int = 5,
    difficulty: str = "mixed",
    *,
    search_context: str = "",
) -> QuizOutput:
    """调用 LLM 生成结构化题目。

    何时调用：同步/异步出题接口的 service 层在内容过滤与参数校验通过后调用；
    使用当前生效的 Prompt 版本与默认模型配置，不暴露版本参数给 HTTP 契约。
    ``search_context`` 为联网搜索得到的参考资料摘要，为空时退化为纯主题出题。
    """
    result, _ = await generate_quiz_with_meta(
        user_input=user_input,
        question_count=question_count,
        difficulty=difficulty,
        search_context=search_context,
    )
    return result

"""AI 出题联网搜索：薄封装 Tavily 工具 + 搜索 Agent + 截断/超时/降级。

设计说明：
- 对外只暴露 ``fetch_search_context(user_input) -> str``；开关关闭、未配置 key、
  超时、异常或空结果时一律返回空串并记 warning 日志，不阻断出题主链路。
- ``tavily_search`` / ``tavily_extract`` 两个工具交给 AI Agent 自主决定调用时机与
  动态参数（深度、完整正文、条数、地区、时效、域名限定等），内部仍委托
  ``langchain_tavily`` 原生 ``TavilySearch`` / ``TavilyExtract`` 执行。
  之所以需要薄封装：``langchain-tavily==0.2.18`` 的 ``TavilySearch._arun`` 禁止在
  调用阶段传 ``max_results`` / ``include_raw_content`` / ``country`` 等参数
  （只能实例化时设置），因此由包装器按模型参数构造原生工具实例后调用。
- 防上下文爆炸：单条搜索结果、单个 URL 提取正文、最终注入出题 Prompt 的参考资料
  均有字符上限（来自配置项）。
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Sequence
from typing import Any, Literal

from langchain.agents import create_agent
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.tools import BaseTool, StructuredTool, ToolException
from langchain_tavily import TavilyExtract, TavilySearch
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.core.logging import get_logger
from app.llm import create_chat_model, resolve_llm_target, run_llm_call
from app.prompts.search import build_search_agent_system_prompt

logger = get_logger(__name__)

# 单次 tavily_extract 最多处理的 URL 数量（控制成本与输出长度）
_MAX_EXTRACT_URLS = 5
# 搜索 Agent 未找到资料时的固定输出标记，命中则降级为空上下文
_NOT_FOUND_MARKER = "未找到相关资料"

# 搜索降级原因提示（展示给前端的 loading 文案，不包含内部异常细节）
_SEARCH_DEGRADED_DISABLED_MESSAGE = "联网搜索未开启，直接开始出题"
_SEARCH_DEGRADED_NO_KEY_MESSAGE = "联网搜索未配置，直接开始出题"
_SEARCH_DEGRADED_TIMEOUT_MESSAGE = "联网搜索超时，已降级为直接出题"
_SEARCH_DEGRADED_ERROR_MESSAGE = "联网搜索失败，已降级为直接出题"
_SEARCH_DEGRADED_EMPTY_MESSAGE = "联网搜索无结果，已降级为直接出题"

_SEARCH_DEPTHS = frozenset({"basic", "advanced", "fast", "ultra-fast"})
_SEARCH_TOPICS = frozenset({"general", "news", "finance"})
_SEARCH_TIME_RANGES = frozenset({"day", "week", "month", "year"})
_EXTRACT_DEPTHS = frozenset({"basic", "advanced"})

SEARCH_TOOL_DESCRIPTION = (
    "联网关键词搜索（Tavily）。适合用户输入为关键词、主题或问题时使用。"
    "可根据主题动态设置参数：简单知识用 search_depth=basic、include_raw_content=false、"
    "max_results=3 左右（只要摘要）；复杂/专业/易混淆知识用 search_depth=advanced、"
    "include_raw_content=true、max_results=5 左右（带完整正文，结果更准但更慢）。"
    "时效性主题设置 time_range 或 start_date/end_date；需要权威来源用 include_domains 限定域名；"
    "地区默认国内（country=china，仅 topic=general 生效），本场景不要切换海外地区。"
)

EXTRACT_TOOL_DESCRIPTION = (
    "提取指定网页 URL 的正文内容（Tavily Extract）。当用户输入包含网址时优先使用。"
    "urls 传一个或多个 http/https 链接；普通页面用 extract_depth=basic，"
    "表格/长文/复杂页面用 extract_depth=advanced；可用 query 传入主题帮助聚焦相关内容。"
)


class _ToolBudget:
    """单次搜索请求内的工具调用预算：AI 自主决策调用次数，代码兜底硬上限。"""

    def __init__(self, max_calls: int) -> None:
        self.max_calls = max(1, int(max_calls))
        self.used = 0

    def consume(self) -> bool:
        """尝试消耗一次调用额度；额度用尽返回 False。"""
        if self.used >= self.max_calls:
            return False
        self.used += 1
        return True


class TavilySearchArgs(BaseModel):
    """tavily_search 工具入参（由 AI 动态选择）。"""

    query: str = Field(description="搜索关键词或问题")
    search_depth: Literal["basic", "advanced", "fast", "ultra-fast"] = Field(
        default="basic",
        description="搜索深度：简单直接的知识用 basic，复杂/专业/需精确细节用 advanced",
    )
    include_raw_content: bool = Field(
        default=False,
        description=(
            "是否返回完整网页正文：简单知识 false（只要搜索摘要，更快更省上下文）；"
            "复杂、易混淆或需要精确数据时 true"
        ),
    )
    max_results: int = Field(
        default=5,
        ge=1,
        le=20,
        description="返回结果条数：简单问题 3 条左右，复杂问题可调高；服务端存在硬上限",
    )
    topic: Literal["general", "news", "finance"] = Field(
        default="general",
        description="主题类型：通用知识 general、时事新闻 news、金融财经 finance",
    )
    country: str | None = Field(
        default=None,
        description=(
            "地区偏好，仅 topic=general 时生效；本场景只支持国内，留空即默认 china，"
            "不要设置为海外地区"
        ),
    )
    include_domains: list[str] = Field(
        default_factory=list,
        description="限定只在这些域名内搜索（如官方文档、学术或权威站点），可留空",
    )
    exclude_domains: list[str] = Field(
        default_factory=list,
        description="排除这些域名的结果，可留空",
    )
    time_range: Literal["day", "week", "month", "year"] | None = Field(
        default=None,
        description="时效范围过滤，仅时效性强的主题（新闻、最新技术）设置",
    )
    start_date: str | None = Field(
        default=None, description="起始日期（YYYY-MM-DD），可留空"
    )
    end_date: str | None = Field(
        default=None, description="截止日期（YYYY-MM-DD），可留空"
    )


class TavilyExtractArgs(BaseModel):
    """tavily_extract 工具入参（由 AI 动态选择）。"""

    urls: list[str] = Field(description="要提取正文的网页链接列表，仅支持 http/https")
    extract_depth: Literal["basic", "advanced"] = Field(
        default="basic",
        description="提取深度：普通页面 basic，表格/长文/复杂页面 advanced",
    )
    query: str | None = Field(
        default=None,
        description="可选，提取聚焦的主题，帮助优先保留相关内容",
    )


def _truncate_text(text: str, max_chars: int) -> str:
    """按上限截断文本（不追加后缀，确保结果不超过上限）。"""
    if max_chars <= 0:
        return ""
    return text[:max_chars]


def _sanitize_urls(urls: Sequence[str] | None) -> list[str]:
    """过滤非 http/https 链接、去重并限制数量。"""
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in urls or []:
        url = str(raw or "").strip()
        if not url.lower().startswith(("http://", "https://")):
            continue
        if url in seen:
            continue
        seen.add(url)
        cleaned.append(url)
        if len(cleaned) >= _MAX_EXTRACT_URLS:
            break
    return cleaned


def _sanitize_domains(domains: Sequence[str] | None) -> list[str]:
    """清理域名参数：去空白、转小写、去重，最多保留 10 个。"""
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in domains or []:
        domain = str(raw or "").strip().lower()
        if not domain or domain in seen:
            continue
        seen.add(domain)
        cleaned.append(domain)
        if len(cleaned) >= 10:
            break
    return cleaned


def _format_search_results(
    query: str,
    raw: dict[str, Any],
    *,
    item_max_chars: int,
) -> str:
    """把 Tavily 搜索结果格式化为紧凑文本，单条内容按上限截断。"""
    results = raw.get("results") or []
    if not results:
        return f"搜索关键词：{query}\n未找到搜索结果。"

    lines = [f"搜索关键词：{query}", f"共返回 {len(results)} 条结果："]
    for index, item in enumerate(results, start=1):
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        url = str(item.get("url") or "").strip()
        # include_raw_content=True 时优先用完整正文，否则回退搜索摘要 content
        raw_content = item.get("raw_content")
        content = raw_content if raw_content else item.get("content")
        content = _truncate_text(str(content or "").strip(), item_max_chars)
        lines.append(f"[{index}] {title}\nURL: {url}\n内容: {content}\n")
    return "\n".join(lines).strip()


def _format_extract_results(raw: dict[str, Any], *, item_max_chars: int) -> str:
    """把 Tavily 网页提取结果格式化为紧凑文本，每个 URL 正文按上限截断。"""
    results = raw.get("results") or []
    failed = raw.get("failed_results") or []
    lines = [f"网页正文提取：成功 {len(results)} 个，失败 {len(failed)} 个"]
    for index, item in enumerate(results, start=1):
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        content = _truncate_text(
            str(item.get("raw_content") or "").strip(), item_max_chars
        )
        lines.append(f"[{index}] URL: {url}\n正文: {content}\n")
    for item in failed[:3]:
        if isinstance(item, dict):
            reason = str(item.get("error") or "未知原因")[:100]
            lines.append(f"提取失败：{item.get('url')}（{reason}）")
    return "\n".join(lines).strip()


async def _run_tavily_search(
    *,
    budget: _ToolBudget,
    query: str,
    search_depth: str = "basic",
    include_raw_content: bool = False,
    max_results: int = 5,
    topic: str = "general",
    country: str | None = None,
    include_domains: list[str] | None = None,
    exclude_domains: list[str] | None = None,
    time_range: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> str:
    """tavily_search 工具实现：按模型参数构造原生 TavilySearch 并返回截断后的文本。"""
    settings = get_settings()
    if not budget.consume():
        logger.warning(
            "联网搜索工具调用次数已达上限：tool=tavily_search used=%s/%s",
            budget.used,
            budget.max_calls,
        )
        return (
            f"已达到工具调用次数上限（最多 {budget.max_calls} 次），"
            "请立即基于已获取的信息输出最终摘要。"
        )

    normalized_query = (query or "").strip()
    if not normalized_query:
        return "搜索关键词不能为空，请提供 query 后重试。"

    resolved_depth = search_depth if search_depth in _SEARCH_DEPTHS else "basic"
    resolved_topic = topic if topic in _SEARCH_TOPICS else "general"
    resolved_time_range = (
        time_range if time_range in _SEARCH_TIME_RANGES else None
    )
    # 模型可动态调大条数，但硬上限由配置兜底
    resolved_max_results = min(
        max(int(max_results or settings.web_search_max_results), 1),
        settings.web_search_max_results,
    )
    # 地区先只支持国内：默认 china；仅 topic=general 时传给 Tavily
    resolved_country: str | None = None
    if resolved_topic == "general":
        candidate_country = (
            country or settings.web_search_default_country or ""
        ).strip().lower()
        resolved_country = candidate_country or None
    resolved_include_domains = _sanitize_domains(include_domains)
    resolved_exclude_domains = _sanitize_domains(exclude_domains)

    logger.info(
        "联网搜索工具调用开始：tool=tavily_search query=%s search_depth=%s "
        "include_raw_content=%s max_results=%s topic=%s country=%s time_range=%s",
        normalized_query[:100],
        resolved_depth,
        include_raw_content,
        resolved_max_results,
        resolved_topic,
        resolved_country,
        resolved_time_range,
    )
    started = time.perf_counter()
    try:
        # 原生 TavilySearch 的 max_results/include_raw_content/country 等只能在
        # 实例化时设置，因此每次按模型动态参数构造实例后委托调用。
        native_tool = TavilySearch(
            tavily_api_key=settings.tavily_api_key,
            max_results=resolved_max_results,
            include_raw_content=include_raw_content,
            country=resolved_country,
            search_depth=resolved_depth,
            topic=resolved_topic,
            include_answer=False,
            include_images=False,
            include_domains=resolved_include_domains or None,
            exclude_domains=resolved_exclude_domains or None,
            time_range=resolved_time_range,
        )
        raw = await native_tool._arun(
            query=normalized_query,
            start_date=(start_date or None),
            end_date=(end_date or None),
        )
    except ToolException as exc:
        elapsed_ms = (time.perf_counter() - started) * 1000
        logger.warning(
            "联网搜索工具无结果：tool=tavily_search query=%s elapsed_ms=%.2f reason=%s",
            normalized_query[:100],
            elapsed_ms,
            str(exc)[:200],
        )
        return (
            f"未找到搜索结果（{str(exc)[:200]}）。"
            "可以调整关键词、放宽时间范围或更换搜索参数后重试。"
        )
    except Exception as exc:
        elapsed_ms = (time.perf_counter() - started) * 1000
        logger.warning(
            "联网搜索工具调用异常：tool=tavily_search query=%s elapsed_ms=%.2f "
            "error_type=%s error=%s",
            normalized_query[:100],
            elapsed_ms,
            type(exc).__name__,
            str(exc)[:200],
        )
        return (
            f"tavily_search 调用失败（{type(exc).__name__}），"
            "请尝试调整参数或改用其它关键词。"
        )

    elapsed_ms = (time.perf_counter() - started) * 1000
    if isinstance(raw, dict) and raw.get("error"):
        logger.warning(
            "联网搜索工具返回错误：tool=tavily_search query=%s elapsed_ms=%.2f error_type=%s",
            normalized_query[:100],
            elapsed_ms,
            type(raw.get("error")).__name__,
        )
        return (
            f"tavily_search 调用失败（{type(raw.get('error')).__name__}），"
            "请尝试调整参数或改用其它关键词。"
        )

    raw_dict = raw if isinstance(raw, dict) else {}
    result_count = len(raw_dict.get("results") or [])
    output = _format_search_results(
        normalized_query,
        raw_dict,
        item_max_chars=settings.web_search_result_item_max_chars,
    )
    logger.info(
        "联网搜索工具调用结束：tool=tavily_search query=%s result_count=%s "
        "output_chars=%s elapsed_ms=%.2f",
        normalized_query[:100],
        result_count,
        len(output),
        elapsed_ms,
    )
    return output


async def _run_tavily_extract(
    *,
    budget: _ToolBudget,
    urls: list[str],
    extract_depth: str = "basic",
    query: str | None = None,
) -> str:
    """tavily_extract 工具实现：按模型参数构造原生 TavilyExtract 并返回截断后的正文。"""
    settings = get_settings()
    if not budget.consume():
        logger.warning(
            "联网搜索工具调用次数已达上限：tool=tavily_extract used=%s/%s",
            budget.used,
            budget.max_calls,
        )
        return (
            f"已达到工具调用次数上限（最多 {budget.max_calls} 次），"
            "请立即基于已获取的信息输出最终摘要。"
        )

    cleaned_urls = _sanitize_urls(urls)
    if not cleaned_urls:
        return "未提供合法的网页链接（仅支持 http:// 或 https:// 开头的 URL），请检查 urls 后重试。"

    resolved_depth = extract_depth if extract_depth in _EXTRACT_DEPTHS else "basic"
    resolved_query = (query or "").strip() or None

    logger.info(
        "联网搜索工具调用开始：tool=tavily_extract urls=%s extract_depth=%s has_query=%s",
        cleaned_urls,
        resolved_depth,
        bool(resolved_query),
    )
    started = time.perf_counter()
    try:
        native_tool = TavilyExtract(
            tavily_api_key=settings.tavily_api_key,
            extract_depth=resolved_depth,
            include_images=False,
        )
        raw = await native_tool._arun(urls=cleaned_urls, query=resolved_query)
    except ToolException as exc:
        elapsed_ms = (time.perf_counter() - started) * 1000
        logger.warning(
            "联网搜索网页提取无结果：tool=tavily_extract urls=%s elapsed_ms=%.2f reason=%s",
            cleaned_urls,
            elapsed_ms,
            str(exc)[:200],
        )
        return (
            f"未能提取到网页正文（{str(exc)[:200]}）。"
            "可以更换链接或调整 extract_depth 后重试。"
        )
    except Exception as exc:
        elapsed_ms = (time.perf_counter() - started) * 1000
        logger.warning(
            "联网搜索网页提取异常：tool=tavily_extract urls=%s elapsed_ms=%.2f "
            "error_type=%s error=%s",
            cleaned_urls,
            elapsed_ms,
            type(exc).__name__,
            str(exc)[:200],
        )
        return (
            f"tavily_extract 调用失败（{type(exc).__name__}），"
            "请检查链接是否正确或改用 tavily_search。"
        )

    elapsed_ms = (time.perf_counter() - started) * 1000
    if isinstance(raw, dict) and raw.get("error"):
        logger.warning(
            "联网搜索网页提取返回错误：tool=tavily_extract urls=%s elapsed_ms=%.2f error_type=%s",
            cleaned_urls,
            elapsed_ms,
            type(raw.get("error")).__name__,
        )
        return (
            f"tavily_extract 调用失败（{type(raw.get('error')).__name__}），"
            "请检查链接是否正确或改用 tavily_search。"
        )

    raw_dict = raw if isinstance(raw, dict) else {}
    success_count = len(raw_dict.get("results") or [])
    failed_count = len(raw_dict.get("failed_results") or [])
    output = _format_extract_results(
        raw_dict,
        item_max_chars=settings.web_search_extract_item_max_chars,
    )
    logger.info(
        "联网搜索工具调用结束：tool=tavily_extract urls=%s success_count=%s "
        "failed_count=%s output_chars=%s elapsed_ms=%.2f",
        cleaned_urls,
        success_count,
        failed_count,
        len(output),
        elapsed_ms,
    )
    return output


def _build_tools(budget: _ToolBudget) -> list[BaseTool]:
    """构建暴露给搜索 Agent 的两个工具（共享本次请求的工具调用预算）。"""

    async def tavily_search(
        query: str,
        search_depth: str = "basic",
        include_raw_content: bool = False,
        max_results: int = 5,
        topic: str = "general",
        country: str | None = None,
        include_domains: list[str] | None = None,
        exclude_domains: list[str] | None = None,
        time_range: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> str:
        return await _run_tavily_search(
            budget=budget,
            query=query,
            search_depth=search_depth,
            include_raw_content=include_raw_content,
            max_results=max_results,
            topic=topic,
            country=country,
            include_domains=include_domains,
            exclude_domains=exclude_domains,
            time_range=time_range,
            start_date=start_date,
            end_date=end_date,
        )

    async def tavily_extract(
        urls: list[str],
        extract_depth: str = "basic",
        query: str | None = None,
    ) -> str:
        return await _run_tavily_extract(
            budget=budget,
            urls=urls,
            extract_depth=extract_depth,
            query=query,
        )

    search_tool = StructuredTool.from_function(
        coroutine=tavily_search,
        name="tavily_search",
        description=SEARCH_TOOL_DESCRIPTION,
        args_schema=TavilySearchArgs,
    )
    extract_tool = StructuredTool.from_function(
        coroutine=tavily_extract,
        name="tavily_extract",
        description=EXTRACT_TOOL_DESCRIPTION,
        args_schema=TavilyExtractArgs,
    )
    return [search_tool, extract_tool]


def _build_search_agent(tools: list[BaseTool], *, max_tool_calls: int) -> Any:
    """创建搜索 Agent（低温度，复用统一模型工厂，绑定搜索/提取工具）。"""
    model = create_chat_model(temperature=0.1)
    return create_agent(
        model=model,
        tools=tools,
        system_prompt=build_search_agent_system_prompt(max_tool_calls),
    )


def _message_text(content: Any) -> str:
    """兼容字符串与多块（list）消息内容，提取纯文本。"""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                text = block.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts)
    return str(content or "")


def _extract_final_answer(messages: Sequence[Any]) -> str:
    """取最后一条含文本的 AI 消息作为搜索摘要。"""
    for message in reversed(messages):
        if not isinstance(message, AIMessage):
            continue
        text = _message_text(message.content).strip()
        if text:
            return text
    return ""


async def _run_search_agent(*, user_input: str, budget: _ToolBudget) -> str:
    """运行搜索 Agent 并返回最终摘要文本（异常由 fetch_search_context 统一降级）。"""
    settings = get_settings()
    tools = _build_tools(budget)
    agent = _build_search_agent(
        tools, max_tool_calls=settings.web_search_max_tool_calls
    )
    provider, model_name = resolve_llm_target()
    # 每次工具调用 ≈ 2 个图步骤（模型决策 + 工具执行），再留出最终总结步骤
    recursion_limit = settings.web_search_max_tool_calls * 2 + 3
    call_result = await run_llm_call(
        provider=provider,
        model=model_name,
        call=lambda: agent.ainvoke(
            {"messages": [HumanMessage(content=user_input)]},
            config={"recursion_limit": recursion_limit},
        ),
        temperature=0.1,
        logger=logger,
        operation="quiz_web_search",
    )
    result = call_result.data
    messages = result.get("messages", []) if isinstance(result, dict) else []
    return _extract_final_answer(messages)


def _notify_degraded(
    on_degraded: Callable[[str], None] | None, message: str
) -> None:
    if on_degraded is not None:
        on_degraded(message)


async def fetch_search_context(
    user_input: str,
    *,
    on_degraded: Callable[[str], None] | None = None,
) -> str:
    """获取联网搜索参考资料（关键词搜索或网页 URL 提取由搜索 Agent 自主决定）。

    何时调用：同步/异步出题在内容过滤与 doc_id 校验通过后调用；任何失败均降级为空串。
    ``on_degraded`` 可选回调：搜索未开启/未配置/超时/异常/无结果时接收用户可读的原因文案，
    供异步任务把当前阶段提示透传给前端。
    """
    settings = get_settings()
    if not settings.enable_web_search:
        logger.info(
            "联网搜索已关闭（ENABLE_WEB_SEARCH=false），跳过搜索并降级为空上下文"
        )
        _notify_degraded(on_degraded, _SEARCH_DEGRADED_DISABLED_MESSAGE)
        return ""
    if not (settings.tavily_api_key or "").strip():
        logger.warning("未配置 TAVILY_API_KEY，跳过联网搜索并降级为空上下文")
        _notify_degraded(on_degraded, _SEARCH_DEGRADED_NO_KEY_MESSAGE)
        return ""

    budget = _ToolBudget(settings.web_search_max_tool_calls)
    started = time.perf_counter()
    input_preview = (user_input or "").strip()[:100]
    try:
        raw_answer = await asyncio.wait_for(
            _run_search_agent(user_input=user_input, budget=budget),
            timeout=settings.web_search_timeout_seconds,
        )
    except asyncio.TimeoutError:
        elapsed_ms = (time.perf_counter() - started) * 1000
        logger.warning(
            "联网搜索超时降级：timeout=%ss elapsed_ms=%.2f tool_calls=%s/%s input=%s",
            settings.web_search_timeout_seconds,
            elapsed_ms,
            budget.used,
            budget.max_calls,
            input_preview,
        )
        _notify_degraded(on_degraded, _SEARCH_DEGRADED_TIMEOUT_MESSAGE)
        return ""
    except Exception as exc:
        elapsed_ms = (time.perf_counter() - started) * 1000
        logger.warning(
            "联网搜索失败降级：error_type=%s elapsed_ms=%.2f tool_calls=%s/%s "
            "input=%s message=%s",
            type(exc).__name__,
            elapsed_ms,
            budget.used,
            budget.max_calls,
            input_preview,
            str(exc)[:200],
        )
        _notify_degraded(on_degraded, _SEARCH_DEGRADED_ERROR_MESSAGE)
        return ""

    elapsed_ms = (time.perf_counter() - started) * 1000
    content = (raw_answer or "").strip()
    if not content or _NOT_FOUND_MARKER in content:
        logger.warning(
            "联网搜索未获得有效资料，降级为空上下文：elapsed_ms=%.2f tool_calls=%s/%s input=%s",
            elapsed_ms,
            budget.used,
            budget.max_calls,
            input_preview,
        )
        _notify_degraded(on_degraded, _SEARCH_DEGRADED_EMPTY_MESSAGE)
        return ""

    max_chars = settings.web_search_context_max_chars
    if len(content) > max_chars:
        logger.info(
            "联网搜索上下文截断：original_length=%s max_chars=%s",
            len(content),
            max_chars,
        )
        content = content[:max_chars]

    logger.info(
        "联网搜索完成：elapsed_ms=%.2f tool_calls=%s/%s context_length=%s input=%s",
        elapsed_ms,
        budget.used,
        budget.max_calls,
        len(content),
        input_preview,
    )
    return content


__all__ = [
    "TavilyExtractArgs",
    "TavilySearchArgs",
    "fetch_search_context",
]

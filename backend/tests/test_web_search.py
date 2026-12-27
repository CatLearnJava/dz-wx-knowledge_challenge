"""T13 联网搜索层单测：开关降级、工具薄封装动态参数、截断、超时与预算。"""

from __future__ import annotations

import asyncio

import pytest
from langchain_core.messages import AIMessage
from langchain_core.tools import ToolException

from app.core.config import settings
from app.modules.quiz import web_search


@pytest.fixture(autouse=True)
def _base_search_settings(monkeypatch):
    """统一固定搜索相关配置，避免受本机 .env 影响或触发真实 Tavily 请求。"""
    monkeypatch.setattr(settings, "enable_web_search", True)
    monkeypatch.setattr(settings, "tavily_api_key", "tvly-test-key")
    monkeypatch.setattr(settings, "web_search_timeout_seconds", 5.0)
    monkeypatch.setattr(settings, "web_search_max_results", 5)
    monkeypatch.setattr(settings, "web_search_max_tool_calls", 4)
    monkeypatch.setattr(settings, "web_search_context_max_chars", 4000)
    monkeypatch.setattr(settings, "web_search_result_item_max_chars", 1200)
    monkeypatch.setattr(settings, "web_search_extract_item_max_chars", 1500)
    monkeypatch.setattr(settings, "web_search_default_country", "china")


def _make_tools() -> dict:
    budget = web_search._ToolBudget(settings.web_search_max_tool_calls)
    return {tool.name: tool for tool in web_search._build_tools(budget)}


# ---- fetch_search_context：降级与截断 ----


async def test_fetch_search_context_disabled_skips_agent(monkeypatch):
    monkeypatch.setattr(settings, "enable_web_search", False)
    called = False

    async def fake_run_search_agent(**kwargs):
        nonlocal called
        called = True
        return "不应执行"

    monkeypatch.setattr(web_search, "_run_search_agent", fake_run_search_agent)

    assert await web_search.fetch_search_context("Python 函数") == ""
    assert called is False


async def test_fetch_search_context_missing_api_key_skips_agent(monkeypatch):
    monkeypatch.setattr(settings, "tavily_api_key", "")
    called = False

    async def fake_run_search_agent(**kwargs):
        nonlocal called
        called = True
        return "不应执行"

    monkeypatch.setattr(web_search, "_run_search_agent", fake_run_search_agent)

    assert await web_search.fetch_search_context("Python 函数") == ""
    assert called is False


async def test_fetch_search_context_returns_truncated_agent_summary(monkeypatch):
    monkeypatch.setattr(settings, "web_search_context_max_chars", 20)
    monkeypatch.setattr(
        web_search, "resolve_llm_target", lambda: ("deepseek", "deepseek-chat")
    )
    captured: dict = {}

    class FakeAgent:
        async def ainvoke(self, payload, config=None):
            captured["payload"] = payload
            captured["config"] = config
            return {"messages": [AIMessage(content="A" * 50)]}

    def fake_build_search_agent(tools, *, max_tool_calls):
        captured["tools"] = tools
        captured["max_tool_calls"] = max_tool_calls
        return FakeAgent()

    monkeypatch.setattr(web_search, "_build_search_agent", fake_build_search_agent)

    result = await web_search.fetch_search_context("2026 年 AI Agent 进展")

    assert result == "A" * 20
    assert captured["tools"][0].name == "tavily_search"
    assert captured["tools"][1].name == "tavily_extract"
    assert captured["max_tool_calls"] == settings.web_search_max_tool_calls
    assert captured["payload"]["messages"][0].content == "2026 年 AI Agent 进展"
    assert captured["config"]["recursion_limit"] == (
        settings.web_search_max_tool_calls * 2 + 3
    )


async def test_fetch_search_context_timeout_degrades_to_empty(monkeypatch):
    monkeypatch.setattr(settings, "web_search_timeout_seconds", 0.01)

    async def slow_run_search_agent(**kwargs):
        await asyncio.sleep(1)
        return "迟到的结果"

    monkeypatch.setattr(web_search, "_run_search_agent", slow_run_search_agent)

    assert await web_search.fetch_search_context("Python 函数") == ""


async def test_fetch_search_context_exception_degrades_to_empty(monkeypatch):
    async def boom(**kwargs):
        raise RuntimeError("tavily down")

    monkeypatch.setattr(web_search, "_run_search_agent", boom)

    assert await web_search.fetch_search_context("Python 函数") == ""


async def test_fetch_search_context_empty_or_not_found_marker_degrades(monkeypatch):
    async def empty_answer(**kwargs):
        return "   "

    monkeypatch.setattr(web_search, "_run_search_agent", empty_answer)
    assert await web_search.fetch_search_context("Python 函数") == ""

    async def not_found_answer(**kwargs):
        return "未找到相关资料"

    monkeypatch.setattr(web_search, "_run_search_agent", not_found_answer)
    assert await web_search.fetch_search_context("不存在的主题") == ""


async def test_fetch_search_context_reports_degraded_messages(monkeypatch):
    messages: list[str] = []
    monkeypatch.setattr(settings, "enable_web_search", False)
    assert (
        await web_search.fetch_search_context(
            "Python 函数", on_degraded=messages.append
        )
        == ""
    )
    assert messages == ["联网搜索未开启，直接开始出题"]

    messages.clear()
    monkeypatch.setattr(settings, "enable_web_search", True)
    monkeypatch.setattr(settings, "tavily_api_key", "")

    async def fake_run_search_agent(**kwargs):
        return "不应执行"

    monkeypatch.setattr(web_search, "_run_search_agent", fake_run_search_agent)
    assert (
        await web_search.fetch_search_context(
            "Python 函数", on_degraded=messages.append
        )
        == ""
    )
    assert messages == ["联网搜索未配置，直接开始出题"]

    messages.clear()
    monkeypatch.setattr(settings, "tavily_api_key", "test-key")
    monkeypatch.setattr(settings, "web_search_timeout_seconds", 0.01)

    async def slow_run_search_agent(**kwargs):
        await asyncio.sleep(1)
        return "迟到的结果"

    monkeypatch.setattr(web_search, "_run_search_agent", slow_run_search_agent)
    assert (
        await web_search.fetch_search_context(
            "Python 函数", on_degraded=messages.append
        )
        == ""
    )
    assert messages == ["联网搜索超时，已降级为直接出题"]

    messages.clear()

    async def boom(**kwargs):
        raise RuntimeError("tavily down")

    monkeypatch.setattr(web_search, "_run_search_agent", boom)
    assert (
        await web_search.fetch_search_context(
            "Python 函数", on_degraded=messages.append
        )
        == ""
    )
    assert messages == ["联网搜索失败，已降级为直接出题"]

    messages.clear()

    async def not_found_answer(**kwargs):
        return "未找到相关资料"

    monkeypatch.setattr(web_search, "_run_search_agent", not_found_answer)
    assert (
        await web_search.fetch_search_context(
            "不存在的主题", on_degraded=messages.append
        )
        == ""
    )
    assert messages == ["联网搜索无结果，已降级为直接出题"]


# ---- 工具薄封装：动态参数、上限、截断 ----


async def test_tavily_search_tool_passes_dynamic_params_and_truncates(monkeypatch):
    monkeypatch.setattr(settings, "web_search_max_results", 4)
    monkeypatch.setattr(settings, "web_search_result_item_max_chars", 100)
    captured: dict = {}

    class FakeTavilySearch:
        def __init__(self, **kwargs):
            captured["init"] = kwargs

        async def _arun(self, **kwargs):
            captured["run"] = kwargs
            return {
                "results": [
                    {
                        "title": "AI Agent 进展",
                        "url": "https://example.com/agent",
                        "content": "摘要内容",
                        "raw_content": "R" * 500,
                    }
                ]
            }

    monkeypatch.setattr(web_search, "TavilySearch", FakeTavilySearch)
    tools = _make_tools()

    output = await tools["tavily_search"].ainvoke(
        {
            "query": "2026 AI Agent 进展",
            "search_depth": "advanced",
            "include_raw_content": True,
            "max_results": 10,
            "topic": "general",
            "include_domains": ["Example.COM", "example.com"],
            "time_range": "month",
            "start_date": "2026-01-01",
        }
    )

    init_kwargs = captured["init"]
    assert init_kwargs["tavily_api_key"] == "tvly-test-key"
    # 模型要 10 条，被配置硬上限截断到 4
    assert init_kwargs["max_results"] == 4
    assert init_kwargs["include_raw_content"] is True
    assert init_kwargs["country"] == "china"
    assert init_kwargs["search_depth"] == "advanced"
    assert init_kwargs["topic"] == "general"
    assert init_kwargs["include_answer"] is False
    assert init_kwargs["include_images"] is False
    assert init_kwargs["include_domains"] == ["example.com"]
    assert init_kwargs["time_range"] == "month"
    assert captured["run"] == {
        "query": "2026 AI Agent 进展",
        "start_date": "2026-01-01",
        "end_date": None,
    }
    assert "AI Agent 进展" in output
    assert "https://example.com/agent" in output
    assert "R" * 100 in output
    assert "R" * 101 not in output


async def test_tavily_search_country_only_for_general_topic(monkeypatch):
    captured: dict = {}

    class FakeTavilySearch:
        def __init__(self, **kwargs):
            captured["init"] = kwargs

        async def _arun(self, **kwargs):
            return {
                "results": [
                    {
                        "title": "新闻标题",
                        "url": "https://example.com/news",
                        "content": "搜索摘要",
                        "raw_content": None,
                    }
                ]
            }

    monkeypatch.setattr(web_search, "TavilySearch", FakeTavilySearch)
    tools = _make_tools()

    output = await tools["tavily_search"].ainvoke(
        {"query": "最新消息", "topic": "news", "country": "china"}
    )

    assert captured["init"]["country"] is None
    assert "搜索摘要" in output


async def test_tool_budget_blocks_extra_calls(monkeypatch):
    calls = {"count": 0}

    class FakeTavilySearch:
        def __init__(self, **kwargs):
            pass

        async def _arun(self, **kwargs):
            calls["count"] += 1
            return {
                "results": [
                    {"title": "t", "url": "https://example.com", "content": "内容"}
                ]
            }

    monkeypatch.setattr(web_search, "TavilySearch", FakeTavilySearch)
    budget = web_search._ToolBudget(1)
    tools = {tool.name: tool for tool in web_search._build_tools(budget)}

    first = await tools["tavily_search"].ainvoke({"query": "第一轮"})
    second = await tools["tavily_search"].ainvoke({"query": "第二轮"})

    assert calls["count"] == 1
    assert budget.used == 1
    assert "第一轮" in first
    assert "上限" in second


async def test_tavily_search_no_results_returns_friendly_text(monkeypatch):
    class FakeTavilySearch:
        def __init__(self, **kwargs):
            pass

        async def _arun(self, **kwargs):
            raise ToolException("No search results found")

    monkeypatch.setattr(web_search, "TavilySearch", FakeTavilySearch)
    tools = _make_tools()

    output = await tools["tavily_search"].ainvoke({"query": "冷门主题"})

    assert "未找到搜索结果" in output


async def test_tavily_search_native_error_dict_returns_failure_text(monkeypatch):
    class FakeTavilySearch:
        def __init__(self, **kwargs):
            pass

        async def _arun(self, **kwargs):
            return {"error": ValueError("bad request")}

    monkeypatch.setattr(web_search, "TavilySearch", FakeTavilySearch)
    tools = _make_tools()

    output = await tools["tavily_search"].ainvoke({"query": "Python"})

    assert "tavily_search 调用失败" in output


async def test_tavily_extract_tool_params_sanitizes_urls_and_truncates(monkeypatch):
    monkeypatch.setattr(settings, "web_search_extract_item_max_chars", 80)
    captured: dict = {}

    class FakeTavilyExtract:
        def __init__(self, **kwargs):
            captured["init"] = kwargs

        async def _arun(self, **kwargs):
            captured["run"] = kwargs
            return {
                "results": [
                    {"url": "https://example.com/page", "raw_content": "P" * 300},
                ],
                "failed_results": [
                    {"url": "https://example.com/broken", "error": "timeout"}
                ],
            }

    monkeypatch.setattr(web_search, "TavilyExtract", FakeTavilyExtract)
    tools = _make_tools()

    output = await tools["tavily_extract"].ainvoke(
        {
            "urls": [
                "https://example.com/page",
                "ftp://invalid.example.com",
                "https://example.com/page",
            ],
            "extract_depth": "advanced",
            "query": "核心概念",
        }
    )

    assert captured["init"] == {
        "tavily_api_key": "tvly-test-key",
        "extract_depth": "advanced",
        "include_images": False,
    }
    assert captured["run"] == {
        "urls": ["https://example.com/page"],
        "query": "核心概念",
    }
    assert "URL: https://example.com/page" in output
    assert "P" * 80 in output
    assert "P" * 81 not in output
    assert "https://example.com/broken" in output
    assert "提取失败" in output


async def test_tavily_extract_rejects_invalid_urls_without_calling_tavily(monkeypatch):
    called = False

    class FakeTavilyExtract:
        def __init__(self, **kwargs):
            nonlocal called
            called = True

        async def _arun(self, **kwargs):
            return {}

    monkeypatch.setattr(web_search, "TavilyExtract", FakeTavilyExtract)
    tools = _make_tools()

    output = await tools["tavily_extract"].ainvoke(
        {"urls": ["not-a-url", "ftp://example.com/a"]}
    )

    assert called is False
    assert "未提供合法的网页链接" in output


# ---- Agent 构建与最终答案提取 ----


def test_build_search_agent_uses_factory_and_prompt(monkeypatch):
    captured: dict = {}
    fake_model = object()
    fake_agent = object()

    def fake_create_chat_model(**kwargs):
        captured["model_kwargs"] = kwargs
        return fake_model

    def fake_create_agent(**kwargs):
        captured["agent_kwargs"] = kwargs
        return fake_agent

    monkeypatch.setattr(web_search, "create_chat_model", fake_create_chat_model)
    monkeypatch.setattr(web_search, "create_agent", fake_create_agent)

    tools = web_search._build_tools(web_search._ToolBudget(2))
    result = web_search._build_search_agent(tools, max_tool_calls=3)

    assert result is fake_agent
    assert captured["model_kwargs"] == {"temperature": 0.1}
    assert captured["agent_kwargs"]["model"] is fake_model
    assert captured["agent_kwargs"]["tools"] == tools
    assert "最多调用工具 3 次" in captured["agent_kwargs"]["system_prompt"]


def test_extract_final_answer_skips_empty_tool_call_messages():
    messages = [
        AIMessage(
            content="",
            tool_calls=[
                {"name": "tavily_search", "args": {"query": "x"}, "id": "call_1"}
            ],
        ),
        AIMessage(content="最终总结"),
    ]
    assert web_search._extract_final_answer(messages) == "最终总结"
    assert web_search._extract_final_answer([AIMessage(content="")]) == ""

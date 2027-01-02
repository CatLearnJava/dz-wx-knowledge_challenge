"""Prompt 工程化基础设施单测：模板校验、渲染、注册表、服务与出题接入。"""

from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.llm import run_llm_call
from app.modules.quiz import llm as quiz_llm
from app.modules.quiz.llm_output_schemas import QuizOutput
from app.prompts.base import (
    PromptMessageTemplate,
    PromptRole,
    PromptScenario,
    PromptTemplate,
)
from app.prompts.quiz import (
    QUIZ_GENERATE_PROMPT_V1,
    QUIZ_GENERATE_PROMPT_V2,
    QUIZ_GENERATE_PROMPT_V3,
)
from app.prompts.registry import PromptRegistry, prompt_registry
from app.prompts.renderer import (
    PromptRenderError,
    extract_prompt_variables,
    extract_variables,
    mask_prompt_for_log,
    render_prompt,
    validate_prompt_variables,
)
from app.prompts.service import PromptService, prompt_service


class _RecordingLogger:
    def __init__(self) -> None:
        self.infos: list[str] = []
        self.errors: list[str] = []

    def info(self, msg, *args):
        self.infos.append(msg % args if args else msg)

    def error(self, msg, *args):
        self.errors.append(msg % args if args else msg)


def make_prompt(
    *,
    prompt_id: str = "demo",
    version: str = "v1",
    template: str = "你好 {name}",
    required_variables: list[str] | None = None,
    scenario: PromptScenario = PromptScenario.QUIZ_GENERATE,
    role: PromptRole = PromptRole.USER,
) -> PromptTemplate:
    return PromptTemplate(
        prompt_id=prompt_id,
        name="Demo Prompt",
        scenario=scenario,
        version=version,
        description="测试模板",
        messages=[PromptMessageTemplate(role=role, template=template)],
        required_variables=(
            list(required_variables) if required_variables is not None else ["name"]
        ),
    )


# ---- 模板变量提取与渲染 ----


def test_extract_variables():
    assert extract_variables("你好 {name}，数量 {count}") == {"name", "count"}
    assert extract_variables("没有占位符") == set()


def test_quiz_prompt_registered_and_variables_match():
    prompt = prompt_registry.get("quiz_generate")

    # T15 起生效版本切到 v3（知识库 RAG / 联网补充）；v1/v2 保留用于评测对比与回滚
    assert prompt is QUIZ_GENERATE_PROMPT_V3
    assert prompt.prompt_id == "quiz_generate"
    assert prompt.version == "v3"
    assert prompt.scenario == PromptScenario.QUIZ_GENERATE
    assert [message.role for message in prompt.messages] == [
        PromptRole.SYSTEM,
        PromptRole.USER,
    ]
    assert extract_prompt_variables(prompt) == set(prompt.required_variables) == {
        "user_input",
        "question_count",
        "difficulty",
        "knowledge_base_context_section",
        "web_search_context_section",
    }

    assert prompt_registry.get("quiz_generate", "v1") is QUIZ_GENERATE_PROMPT_V1
    assert prompt_registry.get("quiz_generate", "v2") is QUIZ_GENERATE_PROMPT_V2
    assert prompt_registry.get("quiz_generate", "v3") is QUIZ_GENERATE_PROMPT_V3
    assert extract_prompt_variables(QUIZ_GENERATE_PROMPT_V1) == set(
        QUIZ_GENERATE_PROMPT_V1.required_variables
    ) == {"user_input", "question_count", "difficulty"}


def test_render_prompt_maps_roles_to_langchain_messages():
    prompt = PromptTemplate(
        prompt_id="roles",
        name="角色映射",
        scenario=PromptScenario.QUIZ_GENERATE,
        version="v1",
        messages=[
            PromptMessageTemplate(role=PromptRole.SYSTEM, template="系统 {name}"),
            PromptMessageTemplate(role=PromptRole.USER, template="用户 {name}"),
            PromptMessageTemplate(role=PromptRole.ASSISTANT, template="助手 {name}"),
        ],
        required_variables=["name"],
    )

    messages = render_prompt(prompt, {"name": "小明"})

    assert isinstance(messages[0], SystemMessage)
    assert isinstance(messages[1], HumanMessage)
    assert isinstance(messages[2], AIMessage)
    assert [message.content for message in messages] == [
        "系统 小明",
        "用户 小明",
        "助手 小明",
    ]


def test_render_prompt_strips_surrounding_whitespace():
    prompt = make_prompt(template="  你好 {name}  \n")
    messages = render_prompt(prompt, {"name": "小明"})
    assert messages[0].content == "你好 小明"


def test_render_prompt_missing_required_variable():
    with pytest.raises(PromptRenderError, match="缺少必填变量：name"):
        render_prompt(make_prompt(), {})

    with pytest.raises(PromptRenderError, match="缺少必填变量：name"):
        render_prompt(make_prompt(), {"name": None})


def test_validate_prompt_variables_allows_empty_string():
    prompt = make_prompt(template="问题：{name}")
    validate_prompt_variables(prompt, {"name": ""})


def test_render_prompt_missing_undeclared_template_variable():
    prompt = make_prompt(template="你好 {name} {extra}", required_variables=["name"])
    with pytest.raises(PromptRenderError, match="模板变量未提供"):
        render_prompt(prompt, {"name": "小明"})


def test_quiz_prompt_render_contains_inputs():
    messages = prompt_service.render_by_prompt_id(
        "quiz_generate",
        {
            "user_input": "Python 函数",
            "question_count": 3,
            "difficulty": "easy",
            "knowledge_base_context_section": "",
            "web_search_context_section": "",
        },
    )

    assert isinstance(messages[0], SystemMessage)
    assert isinstance(messages[1], HumanMessage)
    assert "AI 学习教练" in messages[0].content
    assert "题目总数为 3 题" in messages[1].content
    assert "难度要求：easy" in messages[1].content
    assert "Python 函数" in messages[1].content
    assert "{user_input}" not in messages[1].content
    assert "联网搜索补充资料（仅作补充" not in messages[1].content
    assert "知识库参考资料（必须优先" not in messages[1].content


def test_quiz_prompt_v2_renders_with_and_without_search_context():
    base_variables = {
        "user_input": "2026 年 AI Agent 进展",
        "question_count": 5,
        "difficulty": "mixed",
    }

    without_context = prompt_service.render_by_prompt_id(
        "quiz_generate",
        {**base_variables, "search_context_section": ""},
        version="v2",
    )
    assert "联网搜索参考资料（请优先基于以下资料出题）" not in without_context[1].content

    with_context = prompt_service.render_by_prompt_id(
        "quiz_generate",
        {
            **base_variables,
            "search_context_section": "\n联网搜索参考资料（请优先基于以下资料出题）：\n资料A：Agent 进展",
        },
        version="v2",
    )
    assert "优先依据参考资料出题" in with_context[1].content
    assert "资料A：Agent 进展" in with_context[1].content


def test_mask_prompt_for_log_compresses_and_truncates():
    assert mask_prompt_for_log("a\n\n  b\t c", max_length=20) == "a b c"
    assert mask_prompt_for_log("x" * 20, max_length=5) == "xxxxx..."


# ---- 注册表 ----


def test_registry_get_versions_and_active_default():
    registry = PromptRegistry(active_versions={"demo": "v2"})
    v1 = make_prompt(version="v1", template="v1 {name}")
    v2 = make_prompt(version="v2", template="v2 {name}")
    registry.register(v1)
    registry.register(v2)

    assert registry.get("demo") is v2
    assert registry.get("demo", "v1") is v1
    assert registry.list() == [v1, v2]
    assert registry.list("demo") == [v1, v2]
    assert registry.list("other") == []

    with pytest.raises(KeyError, match="demo@v9"):
        registry.get("demo", "v9")
    with pytest.raises(KeyError, match="missing@v1"):
        registry.get("missing")


def test_registry_defaults_to_v1_when_not_configured():
    registry = PromptRegistry()
    prompt = make_prompt()
    registry.register(prompt)
    assert registry.get("demo") is prompt


def test_registry_rejects_duplicate_and_undeclared_variables():
    registry = PromptRegistry()
    prompt = make_prompt()
    registry.register(prompt)

    with pytest.raises(ValueError, match="重复注册：demo@v1"):
        registry.register(prompt)

    bad = make_prompt(template="你好 {name} {undeclared}", required_variables=["name"])
    with pytest.raises(ValueError, match="未声明变量：undeclared"):
        registry.register(bad)


def test_registry_find_by_scenario():
    registry = PromptRegistry(active_versions={"demo": "v2"})
    v1 = make_prompt(version="v1")
    v2 = make_prompt(version="v2")
    registry.register(v1)
    registry.register(v2)

    assert registry.find_by_scenario(PromptScenario.QUIZ_GENERATE) is v2
    assert registry.find_by_scenario(PromptScenario.QUIZ_GENERATE, "v1") is v1
    with pytest.raises(KeyError):
        registry.find_by_scenario(PromptScenario.RAG_QA)


def test_prompt_service_lists_and_renders():
    service = PromptService(prompt_registry)

    assert [(prompt.prompt_id, prompt.version) for prompt in service.list_prompts()] == [
        ("quiz_generate", "v1"),
        ("quiz_generate", "v2"),
        ("quiz_generate", "v3"),
        ("report_generate", "v1"),
        ("image_generate", "v1"),
    ]

    messages = service.render_by_scenario(
        PromptScenario.QUIZ_GENERATE,
        {
            "user_input": "Python 函数",
            "question_count": 3,
            "difficulty": "easy",
            "knowledge_base_context_section": "",
            "web_search_context_section": "",
        },
    )
    assert "Python 函数" in messages[1].content

    with pytest.raises(KeyError):
        service.get_prompt("missing")


def test_image_generate_prompt_registered_and_rendered():
    service = PromptService(prompt_registry)

    prompt = service.get_prompt("image_generate")
    assert prompt.scenario == PromptScenario.IMAGE_GENERATE
    assert prompt.version == "v1"

    messages = service.render_by_scenario(
        PromptScenario.IMAGE_GENERATE,
        {"knowledge_point": "函数定义", "stem": "def 的作用是什么？"},
    )
    assert len(messages) == 1
    assert "函数定义" in messages[0].content
    assert "def 的作用是什么？" in messages[0].content
    assert "不要出现任何文字" in messages[0].content


# ---- LLM 调用元数据与出题链路接入 ----


async def test_run_llm_call_records_prompt_meta_and_logs_version():
    recorder = _RecordingLogger()
    message = AIMessage(
        content="ok",
        usage_metadata={"input_tokens": 1, "output_tokens": 2, "total_tokens": 3},
        response_metadata={"finish_reason": "stop"},
    )

    async def fake_call():
        return message

    result = await run_llm_call(
        provider="deepseek",
        model="deepseek-chat",
        call=fake_call,
        logger=recorder,
        operation="unit_prompt_meta",
        prompt_id="quiz_generate",
        prompt_version="v1",
        scenario="quiz_generate",
    )

    assert result.meta.prompt_id == "quiz_generate"
    assert result.meta.prompt_version == "v1"
    assert result.meta.scenario == "quiz_generate"
    assert recorder.infos
    assert "prompt=quiz_generate@v1" in recorder.infos[0]
    assert "scenario=quiz_generate" in recorder.infos[0]


async def test_generate_quiz_logs_prompt_version_and_passes_messages(monkeypatch):
    recorder = _RecordingLogger()
    output = QuizOutput(
        title="Python 函数基础",
        summary="考察函数定义与调用",
        questions=[
            {
                "id": "q1",
                "type": "single",
                "stem": "Python 中用于定义函数的关键字是？",
                "options": [
                    {"key": "A", "text": "def"},
                    {"key": "B", "text": "func"},
                ],
                "answer": ["A"],
                "explanation": "def 用于定义函数。",
                "knowledge_point": "函数定义",
                "difficulty": "easy",
            }
        ],
    )
    captured: dict = {}

    class FakeMessage:
        pass

    async def fake_structured(messages):
        captured["messages"] = messages
        return {"raw": FakeMessage(), "parsed": output, "parsing_error": None}

    class FakeModel:
        def with_structured_output(self, schema, **kwargs):
            from langchain_core.runnables import RunnableLambda

            return RunnableLambda(fake_structured)

    monkeypatch.setattr(quiz_llm, "logger", recorder)
    monkeypatch.setattr(quiz_llm, "create_chat_model", lambda **kwargs: FakeModel())
    monkeypatch.setattr(
        quiz_llm, "resolve_llm_target", lambda: ("deepseek", "deepseek-chat")
    )

    result = await quiz_llm.generate_quiz(
        user_input="Python 函数",
        question_count=3,
        difficulty="easy",
        search_context="参考资料：Python 3.14 发布",
    )

    assert result is output
    assert captured["messages"]
    assert "Python 函数" in captured["messages"][1].content
    assert "参考资料：Python 3.14 发布" in captured["messages"][1].content
    assert any(
        "prompt=quiz_generate@v3" in info and "scenario=quiz_generate" in info
        for info in recorder.infos
    )

"""Prompt 渲染与变量校验。

模板渲染结果转换为 LangChain 消息，供模型工厂创建的 Chat 模型直接调用。

何时调用：
- 业务调用 LLM 前：通过 PromptService.render_by_* 间接调用 render_prompt；
- 新增/修改 Prompt 时：测试或注册校验会调用 extract_prompt_variables/validate；
- 需要把 Prompt 摘要写入调试日志时：调用 mask_prompt_for_log，禁止输出完整敏感内容。
"""

from __future__ import annotations

import re
from string import Formatter
from typing import Any

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
)

from app.prompts.base import PromptMessageTemplate, PromptRole, PromptTemplate


class PromptRenderError(Exception):
    """Prompt 变量缺失或模板渲染失败。"""


_ROLE_TO_MESSAGE: dict[PromptRole, type[BaseMessage]] = {
    PromptRole.SYSTEM: SystemMessage,
    PromptRole.USER: HumanMessage,
    PromptRole.ASSISTANT: AIMessage,
}


def extract_variables(template: str) -> set[str]:
    """提取模板中通过 ``{变量}`` 占位符引用的变量名。

    何时调用：注册校验（Registry.register）、Prompt 单测和模板编写检查时；
    运行时渲染由 render_prompt 直接 format，不单独调用本函数。
    """
    variables: set[str] = set()
    for _, field_name, _, _ in Formatter().parse(template):
        if field_name:
            variables.add(field_name)
    return variables


def extract_prompt_variables(prompt: PromptTemplate) -> set[str]:
    """提取整个 Prompt 所有消息模板引用的变量名集合。

    何时调用：PromptRegistry.register 注册时校验模板变量是否都已在
    required_variables 中声明；测试也可用它做模板与变量一致性断言。
    """
    variables: set[str] = set()
    for message_template in prompt.messages:
        variables.update(extract_variables(message_template.template))
    return variables


def validate_prompt_variables(
    prompt: PromptTemplate,
    variables: dict[str, Any],
) -> None:
    """校验 Prompt 声明的必填变量是否全部提供且非 None。

    何时调用：render_prompt 渲染前会自动调用；测试或业务参数预检时也可单独调用。
    """
    missing = [
        name
        for name in prompt.required_variables
        if name not in variables or variables[name] is None
    ]
    if missing:
        raise PromptRenderError(f"Prompt 缺少必填变量：{', '.join(missing)}")


def render_prompt(
    prompt: PromptTemplate,
    variables: dict[str, Any],
) -> list[BaseMessage]:
    """渲染 Prompt 模板为 LangChain 消息列表。

    何时调用：业务模块调用 LLM 之前，通常通过 PromptService.render_by_prompt_id
    或 render_by_scenario 间接调用；也可由测试/评测脚本直接渲染指定版本。
    """
    validate_prompt_variables(prompt, variables)

    rendered_messages: list[BaseMessage] = []
    for message_template in prompt.messages:
        try:
            content = message_template.template.format(**variables)
        except KeyError as exc:
            raise PromptRenderError(f"Prompt 模板变量未提供：{exc}") from exc
        except (IndexError, ValueError) as exc:
            raise PromptRenderError(f"Prompt 模板渲染失败：{exc}") from exc

        message_cls = _ROLE_TO_MESSAGE[message_template.role]
        rendered_messages.append(message_cls(content=content.strip()))

    return rendered_messages


def mask_prompt_for_log(content: str, max_length: int = 120) -> str:
    """压缩空白并截断内容，避免完整 Prompt 或敏感信息进入日志。

    何时调用：仅当调试日志确实需要展示 Prompt 文本摘要时调用；
    正常请求日志只记录 prompt_id/prompt_version/scenario，不调用本函数输出正文。
    """
    collapsed = re.sub(r"\s+", " ", content).strip()

    if len(collapsed) <= max_length:
        return collapsed

    return collapsed[:max_length] + "..."


__all__ = [
    "PromptRenderError",
    "extract_variables",
    "extract_prompt_variables",
    "validate_prompt_variables",
    "render_prompt",
    "mask_prompt_for_log",
]

"""PromptService：业务层获取与渲染 Prompt 的统一入口。

何时调用：
- 业务模块调用 LLM 前：调用 render_by_prompt_id / render_by_scenario 获取最终消息；
- 后台 Prompt 查看接口：调用 list_prompts / get_prompt；
- 测试或后续评测脚本：可显式传 version 获取/渲染历史版本做对比。
"""

from __future__ import annotations

from typing import Any

from langchain_core.messages import BaseMessage

from app.prompts.base import PromptScenario, PromptTemplate
from app.prompts.registry import PromptRegistry, prompt_registry
from app.prompts.renderer import render_prompt


class PromptService:
    def __init__(self, registry: PromptRegistry | None = None) -> None:
        self._registry = registry or prompt_registry

    def get_prompt(
        self,
        prompt_id: str,
        version: str | None = None,
    ) -> PromptTemplate:
        """获取 Prompt 模板（不渲染）。

        何时调用：后台 Prompt 详情接口查看模板时，或业务需要读取
        prompt_id/version/scenario 元数据写入日志时；未传 version 取生效版本。
        """
        return self._registry.get(prompt_id=prompt_id, version=version)

    def list_prompts(self) -> list[PromptTemplate]:
        """列出所有已注册 Prompt。

        何时调用：后台 Prompt 列表接口查看可用提示词时，或测试/脚本枚举时。
        """
        return self._registry.list()

    def render_by_prompt_id(
        self,
        prompt_id: str,
        variables: dict[str, Any],
        version: str | None = None,
    ) -> list[BaseMessage]:
        """按 prompt_id 渲染出待发送给 LLM 的消息列表。

        何时调用：业务调用 LLM 前（如 quiz 出题）、或评测脚本指定版本对比时；
        渲染结果直接传给 Chat 模型 ainvoke。
        """
        prompt = self.get_prompt(prompt_id=prompt_id, version=version)
        return render_prompt(prompt=prompt, variables=variables)

    def render_by_scenario(
        self,
        scenario: PromptScenario,
        variables: dict[str, Any],
        version: str | None = None,
    ) -> list[BaseMessage]:
        """按业务场景渲染出待发送给 LLM 的消息列表。

        何时调用：业务只知道场景、不想耦合具体 prompt_id 时，在调用 LLM 前使用；
        未传 version 时匹配该场景当前生效版本。
        """
        prompt = self._registry.find_by_scenario(
            scenario=scenario,
            version=version,
        )
        return render_prompt(prompt=prompt, variables=variables)


prompt_service = PromptService()


__all__ = ["PromptService", "prompt_service"]

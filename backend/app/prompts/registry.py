"""Prompt 注册表：按 ``prompt_id@version`` 管理提示词版本。

何时调用：
- 应用启动导入本模块时：模块末尾注册内置 Prompt（仅初始化时执行一次）；
- 运行期业务请求：不直接调用注册表，统一通过 PromptService 获取/渲染；
- 测试或工具脚本：可构造独立 PromptRegistry 验证版本、重复注册和场景查询。
"""

from __future__ import annotations

from app.prompts.base import PromptScenario, PromptTemplate
from app.prompts.image import IMAGE_GENERATE_PROMPT_V1
from app.prompts.quiz import (
    QUIZ_GENERATE_PROMPT_V1,
    QUIZ_GENERATE_PROMPT_V2,
    QUIZ_GENERATE_PROMPT_V3,
)
from app.prompts.report import REPORT_GENERATE_PROMPT_V1
from app.prompts.renderer import extract_prompt_variables

# 当前各 Prompt 的生效版本；切换版本时只改这里，不改业务调用方
ACTIVE_PROMPT_VERSIONS: dict[str, str] = {
    "quiz_generate": "v3",
    "report_generate": "v1",
    "image_generate": "v1",
}


class PromptRegistry:
    """内存 Prompt 注册表：固定版本不可覆盖，支持按版本/场景/当前生效版本查询。"""

    def __init__(self, active_versions: dict[str, str] | None = None) -> None:
        self._prompts: dict[str, PromptTemplate] = {}
        self._active_versions: dict[str, str] = (
            dict(active_versions) if active_versions is not None else {}
        )

    def register(self, prompt: PromptTemplate) -> None:
        """注册固定版本的 Prompt。

        何时调用：模块导入时的初始化注册，或测试中构造独立注册表时；
        运行期请求不动态注册/覆盖已有版本。
        """
        undeclared = extract_prompt_variables(prompt) - set(prompt.required_variables)
        if undeclared:
            raise ValueError(
                f"Prompt 模板使用了未声明变量：{', '.join(sorted(undeclared))}"
            )

        key = self._build_key(prompt.prompt_id, prompt.version)
        if key in self._prompts:
            raise ValueError(f"Prompt 重复注册：{key}")
        self._prompts[key] = prompt

    def get(self, prompt_id: str, version: str | None = None) -> PromptTemplate:
        """按 ID 获取 Prompt 模板。

        何时调用：一般由 PromptService.get_prompt/render_by_prompt_id 间接调用；
        version 为空时取 ACTIVE_PROMPT_VERSIONS 中的生效版本，未配置则回退 v1。
        """
        resolved_version = version or self._active_versions.get(prompt_id, "v1")
        key = self._build_key(prompt_id, resolved_version)
        if key not in self._prompts:
            raise KeyError(f"Prompt 不存在：{key}")
        return self._prompts[key]

    def list(self, prompt_id: str | None = None) -> list[PromptTemplate]:
        """列出已注册 Prompt。

        何时调用：后台 Prompt 列表接口（通过 PromptService.list_prompts）或测试/脚本检查。
        """
        prompts = list(self._prompts.values())
        if prompt_id is not None:
            prompts = [prompt for prompt in prompts if prompt.prompt_id == prompt_id]
        return prompts

    def find_by_scenario(
        self,
        scenario: PromptScenario,
        version: str | None = None,
    ) -> PromptTemplate:
        """按业务场景查找 Prompt。

        何时调用：业务只持有 PromptScenario 时，由 PromptService.render_by_scenario 间接调用；
        未指定 version 时匹配当前生效版本。
        """
        for prompt in self._prompts.values():
            if prompt.scenario != scenario:
                continue
            if version is not None:
                if prompt.version == version:
                    return prompt
            elif prompt.version == self._active_versions.get(prompt.prompt_id, "v1"):
                return prompt
        raise KeyError(f"场景 Prompt 不存在：{scenario.value}@{version or 'active'}")

    @staticmethod
    def _build_key(prompt_id: str, version: str) -> str:
        return f"{prompt_id}@{version}"


prompt_registry = PromptRegistry(active_versions=ACTIVE_PROMPT_VERSIONS)
prompt_registry.register(QUIZ_GENERATE_PROMPT_V1)
prompt_registry.register(QUIZ_GENERATE_PROMPT_V2)
prompt_registry.register(QUIZ_GENERATE_PROMPT_V3)
prompt_registry.register(REPORT_GENERATE_PROMPT_V1)
prompt_registry.register(IMAGE_GENERATE_PROMPT_V1)


__all__ = ["ACTIVE_PROMPT_VERSIONS", "PromptRegistry", "prompt_registry"]

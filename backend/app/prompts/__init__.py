"""Prompt 工程化基础设施：模板模型、渲染器、注册表与服务。

业务模块统一从 ``app.prompts.service.prompt_service`` 获取并渲染 Prompt；
定义新 Prompt 时新增版本模板并在 ``registry.py`` 中注册。
"""

from app.prompts.base import (
    PromptMessageTemplate,
    PromptRole,
    PromptScenario,
    PromptTemplate,
)
from app.prompts.registry import (
    ACTIVE_PROMPT_VERSIONS,
    PromptRegistry,
    prompt_registry,
)
from app.prompts.renderer import (
    PromptRenderError,
    extract_prompt_variables,
    extract_variables,
    mask_prompt_for_log,
    render_prompt,
    validate_prompt_variables,
)
from app.prompts.service import PromptService, prompt_service

__all__ = [
    "PromptMessageTemplate",
    "PromptRole",
    "PromptScenario",
    "PromptTemplate",
    "ACTIVE_PROMPT_VERSIONS",
    "PromptRegistry",
    "prompt_registry",
    "PromptRenderError",
    "extract_variables",
    "extract_prompt_variables",
    "validate_prompt_variables",
    "render_prompt",
    "mask_prompt_for_log",
    "PromptService",
    "prompt_service",
]

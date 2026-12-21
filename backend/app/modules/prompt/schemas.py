"""后台 Prompt 查看接口响应模型。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from app.prompts.base import PromptScenario


class PromptSummary(BaseModel):
    """Prompt 摘要信息（不包含完整模板内容）。"""

    model_config = ConfigDict(from_attributes=True)

    prompt_id: str
    name: str
    scenario: PromptScenario
    version: str
    description: str
    required_variables: list[str]

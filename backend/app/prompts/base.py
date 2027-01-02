"""Prompt 基础模型：消息角色、业务场景与模板定义。

何时使用：
- 编写新 Prompt 版本时，用这里的模型声明不可变的模板结构与变量；
- 运行时业务代码不直接实例化，而是经 PromptRegistry/PromptService 获取已注册模板。
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class PromptRole(str, Enum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"


class PromptScenario(str, Enum):
    QUIZ_GENERATE = "quiz_generate"
    REPORT_GENERATE = "report_generate"
    IMAGE_GENERATE = "image_generate"
    RAG_QA = "rag_qa"


class PromptMessageTemplate(BaseModel):
    role: PromptRole = Field(..., description="消息角色")
    template: str = Field(..., min_length=1, description="消息模板")


class PromptTemplate(BaseModel):
    """一个固定版本的 Prompt 模板。

    何时使用：定义 Prompt 版本时创建实例并交给 PromptRegistry 注册；
    同一个 prompt_id 的不同版本使用不同 version，固定版本不可原地修改。
    """

    prompt_id: str = Field(..., description="Prompt ID")
    name: str = Field(..., description="Prompt 名称")
    scenario: PromptScenario = Field(..., description="使用场景")
    version: str = Field(default="v1", description="Prompt 版本")
    description: str = Field(default="", description="说明")
    messages: list[PromptMessageTemplate] = Field(
        ...,
        min_length=1,
        description="消息模板列表",
    )
    required_variables: list[str] = Field(
        default_factory=list,
        description="必填变量",
    )

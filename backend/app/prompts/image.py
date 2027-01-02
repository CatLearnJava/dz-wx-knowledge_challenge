"""题目配图场景 Prompt 版本定义。

何时使用：模块导入时由 PromptRegistry 自动注册；配图业务运行时通过
prompt_service 获取并渲染，不在调用方直接拼接提示词。
新增或调整提示词时新增版本（如 IMAGE_GENERATE_PROMPT_V2），不修改 v1。
模板经 ``str.format`` 渲染，正文中的花括号需双写 ``{{ }}`` 转义。
"""

from __future__ import annotations

from app.prompts.base import (
    PromptMessageTemplate,
    PromptRole,
    PromptScenario,
    PromptTemplate,
)

IMAGE_GENERATE_PROMPT_V1 = PromptTemplate(
    prompt_id="image_generate",
    name="题目配图 Prompt",
    scenario=PromptScenario.IMAGE_GENERATE,
    version="v1",
    description="根据题目知识点与题干构建 AI 配图提示词（DashScope 千问-文生图）。",
    required_variables=["knowledge_point", "stem"],
    messages=[
        PromptMessageTemplate(
            role=PromptRole.USER,
            template=(
                "为一道学习闯关题目生成配图。知识点：{knowledge_point}。"
                "题目内容：{stem}。\n"
                "要求：画面聚焦题目描述的核心主体（如具体的单词实物、动植物、历史场景、地理风貌等），"
                "根据内容自行选择最合适的写实摄影或扁平插画风格，构图简洁、主体突出、色彩明快，"
                "适合作为教学配图；画面中不要出现任何文字、字母、水印或题目答案。"
            ),
        ),
    ],
)

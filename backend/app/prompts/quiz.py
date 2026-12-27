"""出题场景 Prompt 版本定义。

何时使用：模块导入时由 PromptRegistry 自动注册；业务运行时通过
prompt_service 获取，不在调用方直接引用本常量。
新增或调整提示词时新增版本（如 QUIZ_GENERATE_PROMPT_V2），不修改 v1。
"""

from __future__ import annotations

from app.prompts.base import (
    PromptMessageTemplate,
    PromptRole,
    PromptScenario,
    PromptTemplate,
)

QUIZ_GENERATE_PROMPT_V1 = PromptTemplate(
    prompt_id="quiz_generate",
    name="同步出题 Prompt",
    scenario=PromptScenario.QUIZ_GENERATE,
    version="v1",
    description="根据用户输入学习内容生成闯关答题题目（迁移自 T02 内联 Prompt）。",
    required_variables=["user_input", "question_count", "difficulty"],
    messages=[
        PromptMessageTemplate(
            role=PromptRole.SYSTEM,
            template=(
                "你是一名专业的 AI 学习教练。请根据用户提供的学习内容设计闯关答题题目，"
                "必须通过提供的工具返回结构化结果，严格遵循工具定义的字段要求，"
                "不要输出任何与工具调用无关的内容。"
            ),
        ),
        PromptMessageTemplate(
            role=PromptRole.USER,
            template="""请根据用户提供的学习内容生成一组用于小程序闯关答题的题目。

要求：
1. 题目总数为 {question_count} 题。
2. 题型包含：单选题(single)、多选题(multiple)、判断题(judge)，比例大致为 3:1:1。
3. 每道题必须包含：题目编号(id)、题型(type)、题干(stem)、选项(options)、正确答案(answer)、详细讲解(explanation)、知识点标签(knowledge_point)、难度(difficulty)。
4. 讲解必须适合初学者阅读，避免过度学术化。
5. 如果用户输入内容过短，可以基于常识进行合理补充，但不要偏离主题。
6. 难度要求：{difficulty}。
7. 判断题选项固定为 A 正确、B 错误。
8. 多选题的正确答案至少 2 个。
9. difficulty 只能取值 easy、medium、hard。

用户学习内容如下：
{user_input}""",
        ),
    ],
)

QUIZ_GENERATE_PROMPT_V2 = PromptTemplate(
    prompt_id="quiz_generate",
    name="同步出题 Prompt（联网搜索增强）",
    scenario=PromptScenario.QUIZ_GENERATE,
    version="v2",
    description="在 v1 基础上支持注入联网搜索参考资料，优先基于资料出题（T13）。",
    required_variables=[
        "user_input",
        "question_count",
        "difficulty",
        "search_context_section",
    ],
    messages=[
        PromptMessageTemplate(
            role=PromptRole.SYSTEM,
            template=(
                "你是一名专业的 AI 学习教练。请根据用户提供的学习内容设计闯关答题题目，"
                "必须通过提供的工具返回结构化结果，严格遵循工具定义的字段要求，"
                "不要输出任何与工具调用无关的内容。"
            ),
        ),
        PromptMessageTemplate(
            role=PromptRole.USER,
            template="""请根据用户提供的学习内容生成一组用于小程序闯关答题的题目。

要求：
1. 题目总数为 {question_count} 题。
2. 题型包含：单选题(single)、多选题(multiple)、判断题(judge)，比例大致为 3:1:1。
3. 每道题必须包含：题目编号(id)、题型(type)、题干(stem)、选项(options)、正确答案(answer)、详细讲解(explanation)、知识点标签(knowledge_point)、难度(difficulty)。
4. 讲解必须适合初学者阅读，避免过度学术化。
5. 如果用户输入内容过短，可以基于常识进行合理补充，但不要偏离主题。
6. 难度要求：{difficulty}。
7. 判断题选项固定为 A 正确、B 错误。
8. 多选题的正确答案至少 2 个。
9. difficulty 只能取值 easy、medium、hard。
10. 当提供「联网搜索参考资料」时，请优先依据参考资料出题，尤其覆盖其中的最新信息与关键事实；当参考资料与常识冲突时，以参考资料为准。

用户学习内容如下：
{user_input}
{search_context_section}""",
        ),
    ],
)

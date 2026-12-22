"""报告场景 Prompt 版本定义。

何时使用：模块导入时由 PromptRegistry 自动注册；报告业务运行时通过
prompt_service 获取，不在调用方直接引用本常量。
新增或调整提示词时新增版本（如 REPORT_GENERATE_PROMPT_V2），不修改 v1。
模板经 ``str.format`` 渲染，JSON 结构示例中的花括号需双写 ``{{ }}`` 转义。
"""

from __future__ import annotations

from app.prompts.base import (
    PromptMessageTemplate,
    PromptRole,
    PromptScenario,
    PromptTemplate,
)

REPORT_GENERATE_PROMPT_V1 = PromptTemplate(
    prompt_id="report_generate",
    name="学习复盘报告 Prompt",
    scenario=PromptScenario.REPORT_GENERATE,
    version="v1",
    description="根据闯关答题记录与得分统计生成结构化复盘报告（迁移自源项目 report_prompt）。",
    required_variables=["topic", "quiz_json", "answer_records", "score_summary"],
    messages=[
        PromptMessageTemplate(
            role=PromptRole.SYSTEM,
            template=(
                "你是一名学习复盘教练。请根据用户本次闯关答题记录生成结构化复盘报告，"
                "必须通过提供的工具返回结构化结果，严格遵循工具定义的字段要求，"
                "不要输出任何与工具调用无关的内容；各字段均为纯文本，"
                "不要使用 Markdown 标记（如加粗、列表符号、代码块）或 HTML 标签。"
            ),
        ),
        PromptMessageTemplate(
            role=PromptRole.USER,
            template="""请根据用户本次闯关答题记录生成一份结构化复盘报告。

要求：
1. 语言风格清晰、鼓励式，但不要空泛。
2. 分析应基于用户真实答题情况，不要编造未出现的结论。
3. 总结要适合移动端阅读，简洁有力。
4. share_quote 应简短有感染力，适合分享到朋友圈。
5. 各字段值为纯文本，不要包含 Markdown 标记或 HTML 标签。
6. accuracy 为 0~100 的整数。

输出结构如下（严格按此结构输出）：
{{
  "accuracy": 80,
  "mastered_points": ["知识点1"],
  "weak_points": ["知识点2"],
  "three_line_summary": ["一句话总结1", "一句话总结2", "一句话总结3"],
  "advice": ["建议1", "建议2"],
  "share_quote": "一句可用于分享的学习金句"
}}

用户主题：{topic}
题库数据：{quiz_json}
答题记录：{answer_records}
统计结果：{score_summary}""",
        ),
    ],
)

"""报告 LLM 结构化输出 Schema。"""

from pydantic import BaseModel, Field


class ReportOutput(BaseModel):
    """AI 生成复盘报告的结构化输出 Schema（字段均为纯文本，不含 Markdown）。"""

    accuracy: int = Field(description="正确率百分比")
    mastered_points: list[str] = Field(description="掌握较好的知识点")
    weak_points: list[str] = Field(description="薄弱知识点")
    three_line_summary: list[str] = Field(description="三句知识总结")
    advice: list[str] = Field(description="后续建议")
    share_quote: str = Field(description="一句可用于分享的学习金句")


__all__ = ["ReportOutput"]

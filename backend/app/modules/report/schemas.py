"""报告接口契约模型。"""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.modules.quiz.schemas import AnswerRecord, Question


class ReportGenerateRequest(BaseModel):
    """报告生成请求：由闯关页的题目数据与答题记录组装。"""

    quiz_id: str = Field(description="闯关会话 ID")
    topic: str = Field(description="学习主题（取题库标题）")
    questions: list[Question] = Field(description="本次闯关的题目列表")
    answer_records: list[AnswerRecord] = Field(description="本次闯关的答题记录")


class ReportGenerateResponse(BaseModel):
    """报告生成响应：与 LLM 结构化报告字段一致，全为纯文本。"""

    accuracy: int = Field(description="正确率百分比")
    mastered_points: list[str] = Field(description="掌握较好的知识点")
    weak_points: list[str] = Field(description="薄弱知识点")
    three_line_summary: list[str] = Field(description="三句知识总结")
    advice: list[str] = Field(description="后续建议")
    share_quote: str = Field(description="一句可用于分享的学习金句")

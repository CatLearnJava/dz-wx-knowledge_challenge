"""LLM 结构化输出 Schema"""

from pydantic import BaseModel, Field

from app.modules.quiz.schemas import Question


class QuizOutput(BaseModel):
    """AI 生成题库的结构化输出 Schema"""

    title: str = Field(description="学习主题")
    summary: str = Field(description="本次题库的主题摘要")
    questions: list[Question] = Field(description="题目列表")


__all__ = ["QuizOutput"]

"""闯关历史模块对外响应模型（列表 / 详情）。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class QuizHistoryItem(BaseModel):
    """闯关历史列表项：仅包含已生成报告的完成局。"""

    quiz_id: str
    title: str
    accuracy: float
    question_count: int
    created_at: str


class QuizHistoryList(BaseModel):
    """分页闯关历史列表。"""

    items: list[QuizHistoryItem]
    total: int
    page: int
    page_size: int


class QuizDetailResponse(BaseModel):
    """单次闯关历史详情（题目 + 答题记录 + 复盘报告）。"""

    quiz_id: str
    title: str
    summary: str
    user_input: str | None = None
    questions: list[dict[str, Any]]
    answer_records: list[dict[str, Any]]
    report: dict[str, Any]
    created_at: str

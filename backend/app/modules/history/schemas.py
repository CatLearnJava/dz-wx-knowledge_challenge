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
    # 出题来源：web(联网搜索) / knowledge(知识库) / knowledge_web(知识库+联网)
    source_type: str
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
    # 出题来源与知识库文档信息，供“再来一组”按原来源复用（尤其 doc_id 知识库出题）
    source_type: str = "web"
    doc_id: str | None = None
    doc_file_name: str | None = None
    use_web_search: bool = False
    questions: list[dict[str, Any]]
    answer_records: list[dict[str, Any]]
    report: dict[str, Any]
    created_at: str

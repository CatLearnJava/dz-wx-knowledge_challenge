"""闯关历史服务：完成局列表、详情与时间格式化。"""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.common.exceptions import NotFoundError
from app.modules.history import repository
from app.modules.history.schemas import (
    QuizDetailResponse,
    QuizHistoryItem,
    QuizHistoryList,
)

SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
_KNOWLEDGE_TEMPLATE_PREFIX = "请基于我上传的知识库文档《"


def _resolve_source_type(quiz_session) -> str:
    """返回会话来源类型；旧记录缺失时按 user_input 模板推断。"""
    source_type = getattr(quiz_session, "source_type", None)
    if source_type:
        return str(source_type)
    user_input = (quiz_session.user_input or "").lstrip()
    if user_input.startswith(_KNOWLEDGE_TEMPLATE_PREFIX):
        return "knowledge"
    return "web"


def format_created_at(value: datetime | None) -> str:
    """将数据库 timestamptz 统一格式化为 Asia/Shanghai 的 YYYY-MM-DD HH:mm:ss。"""
    if value is None:
        return ""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(SHANGHAI_TZ).strftime("%Y-%m-%d %H:%M:%S")


async def list_quiz_history(
    session: AsyncSession,
    *,
    user_id: int,
    page: int,
    page_size: int,
) -> QuizHistoryList:
    """分页获取当前用户已完成且已生成报告的闯关历史。"""
    rows, total = await repository.list_completed_quizzes(
        session, user_id=user_id, page=page, page_size=page_size
    )
    items = [
        QuizHistoryItem(
            quiz_id=quiz_session.quiz_id,
            title=quiz_session.title,
            accuracy=float(answer_record.accuracy),
            question_count=answer_record.total_questions,
            source_type=_resolve_source_type(quiz_session),
            created_at=format_created_at(quiz_session.created_at),
        )
        for quiz_session, answer_record in rows
    ]
    return QuizHistoryList(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    )


async def get_quiz_history_detail(
    session: AsyncSession,
    *,
    quiz_id: str,
    user_id: int,
) -> QuizDetailResponse:
    """获取当前用户单次闯关完整详情；不存在/非本人/未完成统一抛 404。"""
    detail = await repository.get_completed_quiz_detail(
        session, quiz_id=quiz_id, user_id=user_id
    )
    if detail is None:
        raise NotFoundError("闯关记录不存在")

    quiz_session, answer_record, report = detail
    return QuizDetailResponse(
        quiz_id=quiz_session.quiz_id,
        title=quiz_session.title,
        summary=quiz_session.summary or "",
        user_input=quiz_session.user_input,
        source_type=_resolve_source_type(quiz_session),
        doc_id=getattr(quiz_session, "doc_id", None),
        doc_file_name=getattr(quiz_session, "doc_file_name", None),
        use_web_search=bool(getattr(quiz_session, "use_web_search", False)),
        questions=list(quiz_session.questions_json or []),
        answer_records=list(answer_record.records_json or []),
        report=dict(report.report_json or {}),
        created_at=format_created_at(quiz_session.created_at),
    )

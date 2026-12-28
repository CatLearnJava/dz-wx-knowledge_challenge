"""出题模块数据访问层。

遵循路线 B：返回 ORM 实体，不手工拼 dict；写操作在函数内 commit。
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import QuizSession


async def save_quiz_session(
    session: AsyncSession,
    *,
    quiz_id: str,
    user_id: int | None,
    title: str,
    summary: str,
    user_input: str,
    questions_json: list[dict],
    source_type: str = "web",
    doc_id: str | None = None,
    doc_file_name: str | None = None,
    use_web_search: bool = False,
) -> QuizSession:
    """新增一条闯关会话并落库，返回 QuizSession ORM 实体。"""
    quiz_session = QuizSession(
        quiz_id=quiz_id,
        user_id=user_id,
        title=title,
        summary=summary,
        user_input=user_input,
        source_type=source_type,
        doc_id=doc_id,
        doc_file_name=doc_file_name,
        use_web_search=bool(use_web_search),
        questions_json=questions_json,
    )
    session.add(quiz_session)
    await session.flush()
    await session.commit()
    return quiz_session

"""出题路由：POST /api/v1/quiz/generate（同步出题主链路）。"""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.auth import get_optional_user
from app.common.response import ApiResponse
from app.db.session import get_db
from app.modules.quiz import service
from app.modules.quiz.schemas import QuizGenerateRequest, QuizGenerateResponse

router = APIRouter(prefix="/quiz", tags=["quiz"])


@router.post(
    "/generate",
    response_model=ApiResponse[QuizGenerateResponse],
    summary="同步生成闯关题目",
    description=(
        "根据用户输入的学习内容调用 LLM 生成 3~10 道题目，并返回统一包装的题目列表。\n\n"
        "- 请求 `user_input` 命中敏感词：HTTP 400 / code 4000；\n"
        "- `doc_id` 非空（知识库出题暂未开放）：HTTP 400 / code 4001；\n"
        "- 携带合法小程序用户 token（`aud=miniapp`）时落库 `quiz_sessions`，否则按游客处理不落库；\n"
        "- 请求参数校验失败：HTTP 422 / code 4220；LLM 调用或解析失败：HTTP 500 / code 5001。"
    ),
)
async def quiz_generate(
    req: QuizGenerateRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    user_id: Annotated[int | None, Depends(get_optional_user)],
) -> ApiResponse[QuizGenerateResponse]:
    result = await service.handle_quiz_generate(db, req, user_id=user_id)
    return ApiResponse[QuizGenerateResponse].success(data=result)

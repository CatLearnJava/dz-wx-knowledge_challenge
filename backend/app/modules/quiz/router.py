"""出题路由：POST /api/v1/quiz/generate（同步出题主链路）。"""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.auth import get_optional_user
from app.common.response import ApiResponse
from app.db.session import get_db
from app.modules.quiz import service
from app.modules.quiz.schemas import QuizGenerateRequest

router = APIRouter(prefix="/quiz", tags=["quiz"])


@router.post("/generate", response_model=ApiResponse)
async def quiz_generate(
    req: QuizGenerateRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    user_id: Annotated[int | None, Depends(get_optional_user)],
) -> ApiResponse:
    result = await service.handle_quiz_generate(db, req, user_id=user_id)
    return ApiResponse.success(data=result.model_dump())

"""闯关历史路由：GET /api/v1/users/quizzes 与 GET /api/v1/users/quizzes/{quiz_id}。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.auth import get_current_user
from app.common.response import ApiResponse, ErrorResponse
from app.db.models import User
from app.db.session import get_db
from app.modules.history import service
from app.modules.history.schemas import QuizDetailResponse, QuizHistoryList

router = APIRouter(prefix="/users", tags=["history"])

_AUTH_RESPONSES = {
    401: {
        "model": ErrorResponse,
        "description": "未登录、token 无效/过期、token 非小程序用户域，或账号不存在/已停用",
    },
}


@router.get(
    "/quizzes",
    response_model=ApiResponse[QuizHistoryList],
    summary="获取当前用户闯关历史（分页）",
    description=(
        "需要小程序用户 token。\n\n"
        "只返回当前用户**已完成且已生成报告**的闯关记录（同时存在答题记录与报告），按完成时间倒序分页。"
    ),
    responses=_AUTH_RESPONSES,
)
async def list_quiz_history(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
    page: Annotated[int, Query(ge=1, description="页码，从 1 开始")] = 1,
    page_size: Annotated[
        int, Query(ge=1, le=50, description="每页条数，1-50")
    ] = 10,
) -> ApiResponse[QuizHistoryList]:
    data = await service.list_quiz_history(
        session, user_id=current_user.id, page=page, page_size=page_size
    )
    return ApiResponse[QuizHistoryList].success(data=data)


@router.get(
    "/quizzes/{quiz_id}",
    response_model=ApiResponse[QuizDetailResponse],
    summary="获取单次闯关历史详情",
    description=(
        "需要小程序用户 token。\n\n"
        "仅可查看本人已完成且已生成报告的闯关记录；不存在、非本人或未完成统一返回 404（错误码 4040）。"
    ),
    responses={
        **_AUTH_RESPONSES,
        404: {
            "model": ErrorResponse,
            "description": "闯关记录不存在、非本人记录或尚未完成且未生成报告",
        },
    },
)
async def get_quiz_history_detail(
    quiz_id: Annotated[str, Path(description="闯关会话业务 ID")],
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ApiResponse[QuizDetailResponse]:
    data = await service.get_quiz_history_detail(
        session, quiz_id=quiz_id, user_id=current_user.id
    )
    return ApiResponse[QuizDetailResponse].success(data=data)

"""用户路由：GET /api/v1/users/me（内部账号当前资料）。"""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.auth import get_current_user
from app.common.response import ApiResponse, ErrorResponse
from app.db.models import User
from app.db.session import get_db
from app.modules.user import repository as user_repository
from app.modules.user.schemas import UserInfo

router = APIRouter(prefix="/users", tags=["users"])


@router.get(
    "/me",
    response_model=ApiResponse[UserInfo],
    summary="获取当前小程序用户资料",
    description=(
        "需要请求头 `Authorization: Bearer <token>`，且 token 必须为小程序登录签发的 `aud=miniapp` 用户 token。\n\n"
        "返回当前用户基础资料（id、username、nickname、avatar_url、total_xp）以及闯关统计"
        "（quiz_count、correct_count、average_accuracy，仅统计已完成且已生成报告的记录），"
        "不返回 openid 与密码哈希。"
    ),
    responses={
        401: {
            "model": ErrorResponse,
            "description": "未登录、token 无效/过期、token 非小程序用户域，或账号不存在/已停用",
        },
    },
)
async def get_me(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ApiResponse[UserInfo]:
    quiz_count, correct_count, average_accuracy = (
        await user_repository.get_user_quiz_stats(session, current_user.id)
    )
    data = UserInfo.model_validate(current_user).model_copy(
        update={
            "quiz_count": quiz_count,
            "correct_count": correct_count,
            "average_accuracy": average_accuracy,
        }
    )
    return ApiResponse[UserInfo].success(data=data)

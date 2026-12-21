"""用户路由：GET /api/v1/users/me（内部账号当前资料）。"""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.common.auth import get_current_user
from app.common.response import ApiResponse, ErrorResponse
from app.db.models import User
from app.modules.user.schemas import UserInfo

router = APIRouter(prefix="/users", tags=["users"])


@router.get(
    "/me",
    response_model=ApiResponse[UserInfo],
    summary="获取当前小程序用户资料",
    description=(
        "需要请求头 `Authorization: Bearer <token>`，且 token 必须为小程序登录签发的 `aud=miniapp` 用户 token。\n\n"
        "返回当前用户基础资料（id、username、nickname、avatar_url、total_xp），不返回 openid 与密码哈希。"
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
) -> ApiResponse[UserInfo]:
    return ApiResponse[UserInfo].success(
        data=UserInfo.model_validate(current_user)
    )

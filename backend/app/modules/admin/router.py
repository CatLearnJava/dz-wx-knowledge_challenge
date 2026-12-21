"""后台管理路由骨架（需 aud=admin 的管理员 token）。"""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.common.auth import get_current_admin
from app.common.response import ApiResponse, ErrorResponse
from app.db.models import AdminUser
from app.modules.admin.schemas import AdminPingResponse

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get(
    "/ping",
    response_model=ApiResponse[AdminPingResponse],
    summary="后台管理员鉴权连通性测试",
    description=(
        "需要 Web 后台管理员 token（`aud=admin`，可通过 `/api/v1/admin/auth/mock-login` 获取）。\n\n"
        "用于验证后台鉴权链路与路由骨架，成功返回 pong、当前管理员 ID 与用户名；小程序用户 token 不可访问。"
    ),
    responses={
        401: {
            "model": ErrorResponse,
            "description": "未登录、token 无效/过期、token 非管理员域，或管理员账号不存在/已停用",
        },
    },
)
async def admin_ping(
    current_admin: Annotated[AdminUser, Depends(get_current_admin)],
) -> ApiResponse[AdminPingResponse]:
    data = AdminPingResponse(
        admin_id=current_admin.id,
        username=current_admin.username,
    )
    return ApiResponse[AdminPingResponse].success(data=data)

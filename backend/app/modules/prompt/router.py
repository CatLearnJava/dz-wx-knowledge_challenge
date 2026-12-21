"""后台 Prompt 只读查看路由（需要 aud=admin 的管理员 token）。

何时调用：仅 Web 后台管理端查看当前已注册 Prompt 及版本详情时调用；
不在小程序业务请求链路中调用，也不暴露给普通用户 token。
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.common.auth import get_current_admin
from app.common.exceptions import NotFoundError
from app.common.response import ApiResponse, ErrorResponse
from app.db.models import AdminUser
from app.modules.prompt.schemas import PromptSummary
from app.prompts.base import PromptTemplate
from app.prompts.service import prompt_service

router = APIRouter(prefix="/admin/prompts", tags=["admin-prompts"])


@router.get(
    "",
    response_model=ApiResponse[list[PromptSummary]],
    summary="查看 Prompt 列表",
    description=(
        "列出当前已注册的 Prompt 模板摘要（不含完整模板内容），需要 Web 后台管理员 token。"
    ),
    responses={
        401: {
            "model": ErrorResponse,
            "description": "未登录、token 无效/过期，或 token 非管理员域",
        },
    },
)
async def list_prompts(
    current_admin: Annotated[AdminUser, Depends(get_current_admin)],
) -> ApiResponse[list[PromptSummary]]:
    """后台管理员打开 Prompt 管理/调试页面时调用，返回摘要列表。"""
    prompts = prompt_service.list_prompts()
    data = [PromptSummary.model_validate(prompt) for prompt in prompts]
    return ApiResponse[list[PromptSummary]].success(data=data)


@router.get(
    "/{prompt_id}",
    response_model=ApiResponse[PromptTemplate],
    summary="查看 Prompt 详情",
    description=(
        "按 `prompt_id` 查询指定版本的完整 Prompt 模板；未传 `version` 时返回当前生效版本。"
    ),
    responses={
        401: {
            "model": ErrorResponse,
            "description": "未登录、token 无效/过期，或 token 非管理员域",
        },
        404: {
            "model": ErrorResponse,
            "description": "Prompt 或指定版本不存在",
        },
    },
)
async def get_prompt_detail(
    prompt_id: str,
    current_admin: Annotated[AdminUser, Depends(get_current_admin)],
    version: Annotated[
        str | None, Query(description="Prompt 版本，缺省为当前生效版本")
    ] = None,
) -> ApiResponse[PromptTemplate]:
    """后台管理员查看某个 Prompt 的完整模板或指定历史版本时调用。"""
    try:
        prompt = prompt_service.get_prompt(prompt_id=prompt_id, version=version)
    except KeyError as exc:
        target = f"{prompt_id}@{version}" if version else prompt_id
        raise NotFoundError(f"Prompt 不存在：{target}") from exc
    return ApiResponse[PromptTemplate].success(data=prompt)

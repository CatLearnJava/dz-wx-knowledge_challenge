"""用户路由：GET / PUT /api/v1/users/me 与头像上传（当前小程序用户资料与资料更新）。"""

from typing import Annotated

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.auth import get_current_user
from app.common.exceptions import NotFoundError
from app.common.response import ApiResponse, ErrorResponse
from app.db.models import User
from app.db.session import get_db
from app.modules.user import repository as user_repository
from app.modules.user import service as user_service
from app.modules.user.schemas import UserInfo, UserProfileUpdateRequest

router = APIRouter(prefix="/users", tags=["users"])


async def _load_user_info(session: AsyncSession, user: User) -> UserInfo:
    quiz_count, correct_count, average_accuracy = (
        await user_repository.get_user_quiz_stats(session, user.id)
    )
    return UserInfo.model_validate(user).model_copy(
        update={
            "quiz_count": quiz_count,
            "correct_count": correct_count,
            "average_accuracy": average_accuracy,
        }
    )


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
    data = await _load_user_info(session, current_user)
    return ApiResponse[UserInfo].success(data=data)


@router.put(
    "/me",
    response_model=ApiResponse[UserInfo],
    summary="更新当前小程序用户资料",
    description=(
        "需要请求头 `Authorization: Bearer <token>`，且 token 必须为小程序登录签发的 `aud=miniapp` 用户 token。\n\n"
        "仅更新请求体中传入的 `nickname` / `avatar_url`，未传字段保持不变；"
        "`nickname` 去除首尾空白后长度 1~100，`avatar_url` 长度 0~500。"
        "更换头像请优先使用 `POST /api/v1/users/me/avatar` 上传图片，由服务端上传 COS 并返回永久 URL。\n\n"
        "成功返回更新后的完整资料（含闯关统计），不返回 openid 与密码哈希。"
    ),
    responses={
        401: {
            "model": ErrorResponse,
            "description": "未登录、token 无效/过期、token 非小程序用户域，或账号不存在/已停用",
        },
        422: {
            "model": ErrorResponse,
            "description": "昵称为空/超长或头像地址超长",
        },
    },
)
async def update_me(
    req: UserProfileUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ApiResponse[UserInfo]:
    await user_repository.update_user_profile(
        session, current_user.id, req.nickname, req.avatar_url
    )
    updated_user = await user_repository.get_user_by_id(session, current_user.id)
    if updated_user is None:
        raise NotFoundError("用户不存在")
    data = await _load_user_info(session, updated_user)
    return ApiResponse[UserInfo].success(data=data)


@router.post(
    "/me/avatar",
    response_model=ApiResponse[UserInfo],
    summary="上传当前用户头像",
    description=(
        "需要请求头 `Authorization: Bearer <token>`，且 token 必须为小程序登录签发的 `aud=miniapp` 用户 token。\n\n"
        "multipart 字段名固定为 `file`，支持 JPG/PNG/WEBP，单文件最大 5MB。"
        "服务端校验文件头后上传腾讯云 COS，将公网 URL 写入用户资料，并返回更新后的完整资料。"
    ),
    responses={
        400: {
            "model": ErrorResponse,
            "description": "文件为空、格式不支持或大小超过 5MB",
        },
        401: {
            "model": ErrorResponse,
            "description": "未登录、token 无效/过期、token 非小程序用户域，或账号不存在/已停用",
        },
        500: {
            "model": ErrorResponse,
            "description": "COS 未配置或上传失败",
        },
    },
)
async def upload_avatar(
    file: Annotated[UploadFile, File(description="头像图片文件（JPG/PNG/WEBP，最大 5MB）")],
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ApiResponse[UserInfo]:
    await user_service.upload_avatar(session, current_user.id, file)
    updated_user = await user_repository.get_user_by_id(session, current_user.id)
    if updated_user is None:
        raise NotFoundError("用户不存在")
    data = await _load_user_info(session, updated_user)
    return ApiResponse[UserInfo].success(data=data)

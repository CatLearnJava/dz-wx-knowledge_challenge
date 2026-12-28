"""知识库路由：文档上传、列表、状态查询、删除（均需小程序用户登录）。"""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Path, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.auth import get_current_user
from app.common.response import ApiResponse, ErrorResponse
from app.db.models import User
from app.db.session import get_db
from app.modules.knowledge import service
from app.modules.knowledge.schemas import (
    KnowledgeListResponse,
    KnowledgeStatusResponse,
    KnowledgeUploadResponse,
)

router = APIRouter(prefix="/knowledge", tags=["knowledge"])

_AUTH_RESPONSES = {
    401: {
        "model": ErrorResponse,
        "description": "未登录、token 无效/过期、token 非小程序用户域，或账号不存在/已停用",
    },
}


@router.post(
    "/documents",
    response_model=ApiResponse[KnowledgeUploadResponse],
    summary="上传知识库文档",
    description=(
        "需要小程序用户 token。支持 PDF/DOCX/MD/TXT，单文件最大 10MB，"
        "每个用户最多保留 10 篇未过期文档（默认保留 7 天）。\n\n"
        "上传后文档状态为 `processing`，后台异步解析并向量化，"
        "通过 `GET /api/v1/knowledge/documents/{doc_id}` 轮询状态。"
    ),
    responses={
        **_AUTH_RESPONSES,
        400: {"model": ErrorResponse, "description": "文件格式、大小、空文件或数量超限"},
    },
)
async def upload_document(
    file: Annotated[UploadFile, File(description="待上传的文档文件")],
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
    file_name: Annotated[
        str | None,
        Form(
            description=(
                "客户端原始文件名（可选）；小程序临时文件路径可能丢失原始文件名，"
                "传此字段用于展示真实文件名与判断扩展名"
            )
        ),
    ] = None,
) -> ApiResponse[KnowledgeUploadResponse]:
    result = await service.handle_upload(
        session,
        user_id=current_user.id,
        filename=(file_name or "").strip() or file.filename,
        upload_file=file,
    )
    return ApiResponse[KnowledgeUploadResponse].success(data=result)


@router.get(
    "/documents",
    response_model=ApiResponse[KnowledgeListResponse],
    summary="获取知识库文档列表",
    description="需要小程序用户 token，仅返回当前用户未过期的文档，按创建时间倒序。",
    responses=_AUTH_RESPONSES,
)
async def list_documents(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ApiResponse[KnowledgeListResponse]:
    result = await service.list_documents(session, user_id=current_user.id)
    return ApiResponse[KnowledgeListResponse].success(data=result)


@router.get(
    "/documents/{doc_id}",
    response_model=ApiResponse[KnowledgeStatusResponse],
    summary="查询知识库文档状态",
    description="需要小程序用户 token，仅可查询本人未过期文档。",
    responses={
        **_AUTH_RESPONSES,
        400: {"model": ErrorResponse, "description": "文档不存在或已过期"},
    },
)
async def get_document_status(
    doc_id: Annotated[str, Path(description="文档业务 ID")],
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ApiResponse[KnowledgeStatusResponse]:
    result = await service.get_document_status(
        session, user_id=current_user.id, doc_id=doc_id
    )
    return ApiResponse[KnowledgeStatusResponse].success(data=result)


@router.delete(
    "/documents/{doc_id}",
    response_model=ApiResponse[None],
    summary="删除知识库文档",
    description="需要小程序用户 token，删除文档向量、本地文件与数据库记录。",
    responses={
        **_AUTH_RESPONSES,
        400: {"model": ErrorResponse, "description": "文档不存在或已过期"},
    },
)
async def delete_document(
    doc_id: Annotated[str, Path(description="文档业务 ID")],
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ApiResponse[None]:
    await service.delete_document(
        session, user_id=current_user.id, doc_id=doc_id
    )
    return ApiResponse[None].success()

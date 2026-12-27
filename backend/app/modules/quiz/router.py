"""出题路由：同步出题、异步出题任务创建与任务状态轮询。"""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.auth import get_optional_user
from app.common.response import ApiResponse
from app.db.session import get_db
from app.modules.quiz import service
from app.modules.quiz.schemas import (
    QuizGenerateRequest,
    QuizGenerateResponse,
    QuizTaskCreateResponse,
    QuizTaskStatusResponse,
)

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


@router.post(
    "/generate/async",
    response_model=ApiResponse[QuizTaskCreateResponse],
    summary="创建异步出题任务",
    description=(
        "创建异步出题任务并立即返回 task_id，后台执行联网搜索(可降级)与 LLM 出题，"
        "前端通过轮询 `GET /api/v1/quiz/task/{task_id}` 获取结果，规避微信小程序长请求超时。\n\n"
        "- 请求体与鉴权方式同同步出题接口；\n"
        "- 请求 `user_input` 命中敏感词：HTTP 400 / code 4000；\n"
        "- `doc_id` 非空（知识库出题暂未开放）：HTTP 400 / code 4001；\n"
        "- 请求参数校验失败：HTTP 422 / code 4220。"
    ),
)
async def quiz_generate_async(
    req: QuizGenerateRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    user_id: Annotated[int | None, Depends(get_optional_user)],
) -> ApiResponse[QuizTaskCreateResponse]:
    result = await service.create_quiz_task(db, req, user_id=user_id)
    return ApiResponse[QuizTaskCreateResponse].success(data=result)


@router.get(
    "/task/{task_id}",
    response_model=ApiResponse[QuizTaskStatusResponse],
    summary="轮询异步出题任务状态",
    description=(
        "查询异步出题任务状态，status 取值：pending / running / completed / failed。\n\n"
        "- `completed` 时 `result` 为与同步出题一致的 `QuizGenerateResponse`；\n"
        "- `failed` 时 `error_message` 为安全失败提示；\n"
        "- 任务不存在：HTTP 500 / code 5001（message=任务不存在）。"
    ),
)
async def quiz_task_status(
    task_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ApiResponse[QuizTaskStatusResponse]:
    result = await service.get_quiz_task_status(db, task_id)
    return ApiResponse[QuizTaskStatusResponse].success(data=result)

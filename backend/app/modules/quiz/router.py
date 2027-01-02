"""出题路由：同步出题、异步出题任务创建与任务状态轮询。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request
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


def _get_client_ip(request: Request) -> str:
    """限流用客户端 IP：直接取连接来源，不信任可伪造的 X-Forwarded-For。"""
    return request.client.host if request.client else "unknown"


@router.post(
    "/generate",
    response_model=ApiResponse[QuizGenerateResponse],
    summary="同步生成闯关题目",
    description=(
        "根据用户输入的学习内容调用 LLM 生成 3~10 道题目，并返回统一包装的题目列表。\n\n"
        "- 请求 `user_input` 命中敏感词：HTTP 400 / code 4000；\n"
        "- `doc_id` 非空时需登录，且文档归属当前用户、未过期、`status=ready`，否则 HTTP 400 / code 4001；\n"
        "- 知识库出题默认只走知识库检索（检索为空/失败直接报错，不静默降级）；"
        "仅当 `use_web_search=true` 时额外调用联网搜索作为补充；\n"
        "- 触发频率限制（登录用户按 ID、游客按 IP，默认每分钟 10 次）：HTTP 429 / code 4290；\n"
        "- 携带合法小程序用户 token（`aud=miniapp`）时落库 `quiz_sessions`，否则按游客处理不落库；\n"
        "- `generate_images=true` 且已登录时，为每道题生成 AI 配图（受每日生图额度限制）；"
        "未登录/额度不足/生图失败不影响出题，通过 `image_notice` 提示；\n"
        "- 请求参数校验失败：HTTP 422 / code 4220；LLM 调用或解析失败：HTTP 500 / code 5001。"
    ),
)
async def quiz_generate(
    req: QuizGenerateRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    user_id: Annotated[int | None, Depends(get_optional_user)],
) -> ApiResponse[QuizGenerateResponse]:
    result = await service.handle_quiz_generate(
        db,
        req,
        user_id=user_id,
        client_ip=_get_client_ip(request),
    )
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
        "- `doc_id` 非空时需登录，且文档归属当前用户、未过期、`status=ready`，否则 HTTP 400 / code 4001；\n"
        "- 登录用户可携带可选请求头 `Idempotency-Key`（1~64 位字母/数字/._:-）：\n"
        "  同一用户相同 key 的重复请求返回已有 `task_id`；同一 key 携带不同出题参数返回 HTTP 409 / code 4090；\n"
        "- 登录用户同参数的进行中任务会直接复用原 `task_id`，不重复创建；\n"
        "- 触发频率限制（登录用户按 ID、游客按 IP，默认每分钟 10 次）或进行中任务达到上限：HTTP 429 / code 4290；\n"
        "- `generate_images=true` 且已登录时，题目生成后继续为题目生成 AI 配图（进度提示「AI 正在为题目生成配图」）；"
        "未登录/额度不足/生图失败不影响出题，通过 `image_notice` 提示；\n"
        "- 请求参数校验失败：HTTP 422 / code 4220。"
    ),
)
async def quiz_generate_async(
    req: QuizGenerateRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    user_id: Annotated[int | None, Depends(get_optional_user)],
    idempotency_key: Annotated[
        str | None,
        Header(
            alias="Idempotency-Key",
            min_length=1,
            max_length=64,
            pattern=r"^[A-Za-z0-9._:-]+$",
        ),
    ] = None,
) -> ApiResponse[QuizTaskCreateResponse]:
    result = await service.create_quiz_task(
        db,
        req,
        user_id=user_id,
        client_ip=_get_client_ip(request),
        idempotency_key=idempotency_key,
    )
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

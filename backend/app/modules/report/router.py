"""报告路由：POST /api/v1/report/generate（同步生成 AI 复盘报告）。"""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.auth import get_optional_user
from app.common.response import ApiResponse
from app.db.session import get_db
from app.modules.report import service
from app.modules.report.schemas import ReportGenerateRequest, ReportGenerateResponse

router = APIRouter(prefix="/report", tags=["report"])


@router.post(
    "/generate",
    response_model=ApiResponse[ReportGenerateResponse],
    summary="生成 AI 复盘报告",
    description=(
        "根据闯关题目与答题记录生成结构化复盘报告，返回统一包装的报告字段（均为纯文本）。\n\n"
        "- 携带合法小程序用户 token（`aud=miniapp`）时在单事务内落库 `answer_records`、`reports` 并累加 XP"
        "（`10 + 答对题数 * 2`）；无 token / 无效 token / 管理员 token 按游客处理不落库；\n"
        "- 同一用户重复提交同一 `quiz_id` 时直接返回已落库报告，不重复调用 LLM、不重复加 XP；\n"
        "- 落库任意步骤失败整组回滚（不留部分数据），仍静默返回 HTTP 200 报告；\n"
        "- 请求参数校验失败：HTTP 422 / code 4220；LLM 调用或解析失败：HTTP 500 / code 5004。"
    ),
)
async def report_generate(
    req: ReportGenerateRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    user_id: Annotated[int | None, Depends(get_optional_user)],
) -> ApiResponse[ReportGenerateResponse]:
    result = await service.handle_report_generate(db, req, user_id=user_id)
    return ApiResponse[ReportGenerateResponse].success(data=result)

"""健康检查路由（P1-B）。

契约约束（与源项目保持一致）：
- 路径：``GET /api/v1/health``（``/api/v1`` 前缀由 ``app.api.v1.router`` 聚合时统一添加）；
- 成功响应：裸 JSON ``{"status": "ok"}``，**不**使用 ``{code, message, data}`` 统一包装。

在源项目基础上的增量增强：通过请求级 ``AsyncSession`` 执行 ``SELECT 1`` 探活
PostgreSQL。数据库正常时返回 200 + 契约体；数据库异常时依赖链/查询抛错，
由 FastAPI 返回 5xx，因此该接口同时承担 readiness（就绪探针）职责。
"""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db

router = APIRouter(tags=["health"])


@router.get(
    "/health",
    summary="健康检查",
    description=(
        "检查服务与 PostgreSQL 连通性。\n\n"
        "成功时直接返回裸 JSON `{\"status\": \"ok\"}`，不使用 `{code, message, data}` 统一包装。"
    ),
)
async def health_check(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    # 最轻量的数据库连通性检查；SQLAlchemy 会在请求结束关闭 Session 时归还连接
    await db.execute(text("SELECT 1"))
    return {"status": "ok"}

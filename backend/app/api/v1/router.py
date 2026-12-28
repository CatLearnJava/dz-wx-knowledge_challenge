"""API v1 路由聚合。

所有 v1 业务路由先在各自模块中声明 ``APIRouter``，再统一在此处 ``include_router``，
最后由 ``app.main`` 以 ``prefix=settings.api_v1_prefix``（默认 ``/api/v1``）挂载。
后续 P2 迁移 quiz / report / user / knowledge 路由时，只需在此追加注册。
"""

from fastapi import APIRouter

from app.api.v1.routes.health import router as health_router
from app.modules.admin.router import router as admin_router
from app.modules.auth.router import (
    admin_auth_router,
    router as auth_router,
)
from app.modules.history.router import router as history_router
from app.modules.knowledge.router import router as knowledge_router
from app.modules.prompt.router import router as prompt_router
from app.modules.quiz.router import router as quiz_router
from app.modules.report.router import router as report_router
from app.modules.user.router import router as user_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(quiz_router)
api_router.include_router(report_router)
api_router.include_router(auth_router)
api_router.include_router(admin_auth_router)
api_router.include_router(user_router)
api_router.include_router(history_router)
api_router.include_router(knowledge_router)
api_router.include_router(admin_router)
api_router.include_router(prompt_router)

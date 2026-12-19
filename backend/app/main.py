from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.exception_handlers import register_exception_handlers
from app.core.logging import get_logger, setup_logging
from app.core.middleware import register_middleware
from app.db.session import close_db

## 尽早初始化统一日志（幂等），之后本模块使用 get_logger(__name__) 输出日志
setup_logging()
logger = get_logger(__name__)


## 应用生命周期：启动/关闭钩子
@asynccontextmanager
async def lifespan(app: FastAPI):
    # startup：引擎与连接池采用懒建立，首个请求/探活时才真正连接 PostgreSQL，这里无需预热
    logger.info(
        "应用启动：%s v%s（env=%s, debug=%s）",
        settings.app_name,
        settings.app_version,
        settings.app_env,
        settings.debug,
    )
    yield
    # shutdown：释放连接池全部连接，避免进程退出后残留连接
    await close_db()
    logger.info("应用已关闭，数据库连接池已释放")


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    lifespan=lifespan,
)

## 先注册链路中间件，再注册统一异常处理器
register_middleware(app)
register_exception_handlers(app)


@app.get("/")
async def root():
    return {"message": "Hello World"}


# 业务路由统一带 /api/v1 前缀；health 契约为 GET /api/v1/health -> 裸 {"status": "ok"}
app.include_router(api_router, prefix=settings.api_v1_prefix)

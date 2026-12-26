from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.exception_handlers import register_exception_handlers
from app.core.logging import get_logger, setup_logging
from app.core.middleware import register_cors, register_middleware
from app.db.session import close_db
from app.modules.quiz.service import recover_stale_quiz_tasks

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
    # 进程内异步出题任务无法跨进程存活：启动时把上一个进程遗留的 pending/running 回收为 failed
    await recover_stale_quiz_tasks()
    yield
    # shutdown：释放连接池全部连接，避免进程退出后残留连接
    await close_db()
    logger.info("应用已关闭，数据库连接池已释放")


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    lifespan=lifespan,
)

## 先注册链路中间件，再注册 CORS（置于最外层）与统一异常处理器
register_middleware(app)
register_cors(app)
register_exception_handlers(app)


@app.get("/")
async def root():
    return {"message": "Hello World"}


# 业务路由统一带 /api/v1 前缀；health 契约为 GET /api/v1/health -> 裸 {"status": "ok"}
app.include_router(api_router, prefix=settings.api_v1_prefix)


def run_server() -> None:
    """何时调用：仅通过 ``python -m app.main`` 直接启动服务时调用。"""
    import uvicorn

    # 使用导入字符串以支持 reload；监听地址/端口从配置读取（APP_HOST/APP_PORT）
    uvicorn.run(
        "app.main:app",
        host=settings.app_host,
        port=settings.app_port,
        reload=settings.debug,
    )


if __name__ == "__main__":
    run_server()

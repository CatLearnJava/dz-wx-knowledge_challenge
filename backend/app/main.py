from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.v1.router import api_router
from app.common.exceptions import AppError
from app.common.response import ApiResponse
from app.core.config import settings
from app.core.logging import get_logger, setup_logging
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

@app.get("/")
async def root():
    return {"message": "Hello World"}


# 业务路由统一带 /api/v1 前缀；health 契约为 GET /api/v1/health -> 裸 {"status": "ok"}
app.include_router(api_router, prefix=settings.api_v1_prefix)


@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    """业务异常统一转为 {code, message, data} 契约响应（HTTP 状态码与业务码由异常类定义）。"""
    return JSONResponse(
        status_code=exc.status_code,
        content=ApiResponse.error(code=exc.code, message=exc.message).model_dump(),
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """兜底异常处理：返回 500 / 5000，并记录完整堆栈便于排查。"""
    logger.error("未捕获异常：%s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse(
        status_code=500,
        content=ApiResponse.error(
            code=5000, message="服务器内部错误，请稍后重试"
        ).model_dump(),
    )

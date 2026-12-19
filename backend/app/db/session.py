## 数据库连接核心对象
from collections.abc import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings

## 数据库连接核心对象
engine = create_async_engine(
    url=settings.database_url,  ## 数据库 URL（postgresql+asyncpg://...）
    echo=settings.debug,  ## debug 是 true，会打印 SQL
    pool_pre_ping=settings.db_pool_pre_ping,  ## 取连接前先检查连接是否可用
    pool_size=settings.db_pool_size,  ## 连接池常驻连接数
    max_overflow=settings.db_max_overflow,  ## 允许的突发超额连接数
)

## 异步数据库引擎
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,  ## 工厂生成的会话类为 AsyncSession
    expire_on_commit=False,
)

async def get_db() -> AsyncGenerator[AsyncSession, None]:
    # async with 保证请求结束或异常退出时 session 一定 close，底层连接归还连接池
    async with AsyncSessionLocal() as session:
        try:
            yield session

        except Exception:
            await session.rollback()
            raise


## 应用关闭时调用：释放连接池全部连接（在 FastAPI lifespan 的 shutdown 阶段 await）
async def close_db() -> None:
    await engine.dispose()


## 数据库探活：执行最轻量的 SELECT 1，供健康检查接口在内部调用
async def ping_database() -> bool:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception:
        # 探活只返回布尔结果；具体异常可由调用方按 debug 级别记录日志
        return False

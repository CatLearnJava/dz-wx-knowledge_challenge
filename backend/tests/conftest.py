"""pytest 测试基座。

数据库策略（经确认的本切片方案）：
- 在同一个 Docker pgvector 实例（127.0.0.1:5434）上维护独立测试库
  ``yu_ai_learn_test``，与开发库 ``yu_ai_learn`` 物理隔离；
- session 级同步夹具负责幂等 CREATE DATABASE，并执行权威 DDL
  ``backend/sql/init_postgres.sql``（含扩展、7 张表、索引、CHECK/FK、触发器），
  保证测试验证的是真实交付的建表脚本，而不是 ORM metadata create_all；
- 函数级 ``db_session`` 夹具在每个用例前 TRUNCATE 全部业务表
  （RESTART IDENTITY CASCADE），用例拿到与生产同款的 asyncpg AsyncSession。

测试库连接参数从 ``settings.database_url`` 派生（自动尊重 backend/.env），
仅把库名替换为 ``<原库名>_test``；维护连接走默认的 ``postgres`` 库。
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from pathlib import Path

import asyncpg
import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.common.rate_limit import reset_quiz_generate_rate_limiter
from app.core.config import settings

BACKEND_DIR = Path(__file__).resolve().parents[1]
DDL_FILE = BACKEND_DIR / "sql" / "init_postgres.sql"

_SOURCE_URL = make_url(settings.database_url)
TEST_DB_NAME = f"{_SOURCE_URL.database}_test"

# 按外键依赖反序排列，TRUNCATE ... CASCADE 下顺序其实不敏感，保留显式清单便于阅读
_ALL_TABLES = (
    "image_generation_logs",
    "kb_documents",
    "quiz_tasks",
    "reports",
    "answer_records",
    "quiz_sessions",
    "admin_users",
    "users",
)


def _connection_kwargs(database: str) -> dict:
    return {
        "host": _SOURCE_URL.host or "127.0.0.1",
        "port": _SOURCE_URL.port or 5432,
        "user": _SOURCE_URL.username,
        "password": _SOURCE_URL.password,
        "database": database,
    }


async def _ensure_test_database() -> None:
    """幂等创建测试库并在其中执行最新 DDL（可重复运行）。"""
    admin_conn = await asyncpg.connect(**_connection_kwargs("postgres"))
    try:
        exists = await admin_conn.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1", TEST_DB_NAME
        )
        if not exists:
            # 库名来自本地配置而非用户输入，双引号包裹以兼容大小写/特殊字符
            await admin_conn.execute(f'DROP DATABASE IF EXISTS "{TEST_DB_NAME}"')
            await admin_conn.execute(f'CREATE DATABASE "{TEST_DB_NAME}"')
    finally:
        await admin_conn.close()

    ddl_conn = await asyncpg.connect(**_connection_kwargs(TEST_DB_NAME))
    try:
        ddl_script = DDL_FILE.read_text(encoding="utf-8")
        await ddl_conn.execute(ddl_script)
    finally:
        await ddl_conn.close()


@pytest.fixture(autouse=True)
def _reset_quiz_rate_limiter():
    """每个用例前后清空出题接口内存限流计数，避免用例之间互相影响。"""
    reset_quiz_generate_rate_limiter()
    yield
    reset_quiz_generate_rate_limiter()


@pytest.fixture(scope="session")
def test_database() -> None:
    """同步 session 夹具：用独立短生命周期事件循环完成一次性建库/DDL。"""
    asyncio.run(_ensure_test_database())


@pytest_asyncio.fixture
async def db_session(test_database: None) -> AsyncGenerator[AsyncSession, None]:
    """每个用例一个干净 AsyncSession：先清表，用例后关闭并释放引擎。"""
    test_url = _SOURCE_URL.set(database=TEST_DB_NAME)
    engine = create_async_engine(test_url, future=True)
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    f"TRUNCATE TABLE {', '.join(_ALL_TABLES)} "
                    "RESTART IDENTITY CASCADE"
                )
            )

        async with AsyncSession(bind=engine, expire_on_commit=False) as session:
            yield session
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def session_factory(test_database: None):
    """独立异步会话工厂夹具：供后台任务（替换 AsyncSessionLocal）访问真实测试库。"""
    test_url = _SOURCE_URL.set(database=TEST_DB_NAME)
    engine = create_async_engine(test_url, future=True)
    try:
        yield async_sessionmaker(
            bind=engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
    finally:
        await engine.dispose()

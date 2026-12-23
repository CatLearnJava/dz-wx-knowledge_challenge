"""用户数据访问层（SQLAlchemy 2.1 全异步版）。

- 查询/创建函数直接返回 User ORM 实体（查无返回 None），不再手工拼 dict；
  对外 JSON 字段的裁剪、校验与序列化由 service 层的 Pydantic 模型承担
  （例如 LoginResponse 中的 UserBrief 只暴露 id/nickname/avatar_url/total_xp）；
- 每个函数首参注入 AsyncSession，由 FastAPI ``Depends(get_db)`` 或测试夹具提供；
- 写操作在函数内 commit，保持源项目"一次仓储调用即落库"的实际行为
  （源 service 层没有显式事务边界，report 流程的多次写也是各自提交）；
- commit 后仍可读取实体属性，依赖 AsyncSession 的 expire_on_commit=False 配置；
- 源实现中"连接池为 None 时静默返回 None/0"的降级分支有意移除：
  目标栈 DATABASE_URL 始终有默认值，且 health 已硬依赖数据库。
"""

from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AnswerRecord as AnswerRecordModel
from app.db.models import Report, User


async def find_user_by_openid(session: AsyncSession, openid: str) -> Optional[User]:
    result = await session.execute(select(User).where(User.openid == openid))
    return result.scalar_one_or_none()


async def find_user_by_username(session: AsyncSession, username: str) -> Optional[User]:
    result = await session.execute(select(User).where(User.username == username))
    return result.scalar_one_or_none()


async def create_user(session: AsyncSession, openid: str) -> User:
    user = User(openid=openid)
    session.add(user)
    # flush 触发 INSERT ... RETURNING，取回 IDENTITY 主键与服务端默认值
    await session.flush()
    await session.commit()
    return user


async def find_or_create_user_by_openid(session: AsyncSession, openid: str) -> User:
    """并发安全的 openid 查/建用户。

    使用 PostgreSQL 原子 upsert（ON CONFLICT (openid) DO NOTHING），避免先查后插的竞态：
    并发请求只有一个能插入新行，其余请求等待后查询已提交的同一用户，
    不会触发 uk_users_openid 唯一约束异常，也不会产生重复记录。
    """
    stmt = (
        pg_insert(User)
        .values(openid=openid)
        .on_conflict_do_nothing(index_elements=["openid"])
        .returning(User.id)
    )
    inserted_id = (await session.execute(stmt)).scalar_one_or_none()
    await session.commit()

    if inserted_id is not None:
        user = await session.get(User, inserted_id)
        if user is not None:
            return user

    user = await find_user_by_openid(session, openid)
    if user is None:
        raise RuntimeError("openid 用户创建后未查询到记录")
    return user


async def update_user_profile(
    session: AsyncSession,
    user_id: int,
    nickname: Optional[str],
    avatar_url: Optional[str],
) -> None:
    # 与源实现一致：仅当字段不为 None 时才加入 SET；空字符串是合法更新值
    values: dict[str, Any] = {}
    if nickname is not None:
        values["nickname"] = nickname
    if avatar_url is not None:
        values["avatar_url"] = avatar_url
    if not values:
        return

    await session.execute(update(User).where(User.id == user_id).values(**values))
    await session.commit()


async def add_user_xp_pending(session: AsyncSession, user_id: int, xp: int) -> None:
    """在调用方事务内原子累加 XP，不 commit；供需要单事务编排的链路复用。"""
    # 原子自增，避免读-改-写在并发下丢更新
    await session.execute(
        update(User).where(User.id == user_id).values(total_xp=User.total_xp + xp)
    )


async def add_user_xp(session: AsyncSession, user_id: int, xp: int) -> None:
    await add_user_xp_pending(session, user_id, xp)
    await session.commit()


async def get_user_by_id(session: AsyncSession, user_id: int) -> Optional[User]:
    result = await session.execute(select(User).where(User.id == user_id))
    return result.scalar_one_or_none()


async def get_user_quiz_stats(session: AsyncSession, user_id: int) -> tuple[int, int, int]:
    """统计当前用户已完成且已生成报告的闯关数据：答题记录条数、答对总数、平均正确率。"""
    stmt = (
        select(
            func.count(AnswerRecordModel.id),
            func.coalesce(func.sum(AnswerRecordModel.correct_count), 0),
            func.coalesce(func.avg(AnswerRecordModel.accuracy), 0),
        )
        .select_from(AnswerRecordModel)
        .join(Report, Report.quiz_id == AnswerRecordModel.quiz_id)
        .where(
            AnswerRecordModel.user_id == user_id,
            Report.user_id == user_id,
        )
    )
    row = (await session.execute(stmt)).one()
    return int(row[0]), int(row[1]), int(round(float(row[2])))

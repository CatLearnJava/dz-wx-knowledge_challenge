"""用户数据访问层（SQLAlchemy 2.1 全异步版）。

与源 yu-ai-learn 项目 app/repositories/user_repository.py 的对照约定：
- 函数名、入参（除新增的 session 首参外）保持不变；
- 三个查询/创建函数统一返回 5 个字段（id/openid/nickname/avatar_url/total_xp），
  不返回 created_at/updated_at：源项目仅 find_user_by_openid 查了时间列，
  但 service 层与 UserBrief/UserProfile 契约均未使用，属死字段，有意简化；
- 每个函数首参注入 AsyncSession，由 FastAPI ``Depends(get_db)`` 或测试夹具提供；
- 写操作在函数内 commit，保持源项目"一次仓储调用即落库"的实际行为
  （源 service 层没有显式事务边界，report 流程的多次写也是各自提交）；
- 源实现中"连接池为 None 时静默返回 None/0"的降级分支有意移除：
  目标栈 DATABASE_URL 始终有默认值，且 health 已硬依赖数据库。
"""

from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User


def _to_dict(user: User) -> dict[str, Any]:
    """用户对外契约的 5 个字段（不含时间戳）。"""
    return {
        "id": user.id,
        "openid": user.openid,
        "nickname": user.nickname,
        "avatar_url": user.avatar_url,
        "total_xp": user.total_xp,
    }


async def find_user_by_openid(session: AsyncSession, openid: str) -> Optional[dict]:
    result = await session.execute(select(User).where(User.openid == openid))
    user = result.scalar_one_or_none()
    return _to_dict(user) if user is not None else None


async def create_user(session: AsyncSession, openid: str) -> dict:
    user = User(openid=openid)
    session.add(user)
    # flush 触发 INSERT ... RETURNING，取回 IDENTITY 主键与服务端默认值
    await session.flush()
    await session.commit()
    return _to_dict(user)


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


async def add_user_xp(session: AsyncSession, user_id: int, xp: int) -> None:
    # 原子自增，避免读-改-写在并发下丢更新
    await session.execute(
        update(User).where(User.id == user_id).values(total_xp=User.total_xp + xp)
    )
    await session.commit()


async def get_user_by_id(session: AsyncSession, user_id: int) -> Optional[dict]:
    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    return _to_dict(user) if user is not None else None

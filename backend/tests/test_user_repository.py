"""user_repository 集成测试：真实 PG 测试库 + 真实 AsyncSession。

仓储返回 User ORM 实体（查无返回 None），对外字段裁剪交给 Pydantic schema；
并额外锁定 openid 唯一约束在 ORM 写入路径上同样生效。
"""

from __future__ import annotations

from datetime import datetime

import pytest
from sqlalchemy.exc import IntegrityError

from app.db.models import User
from app.modules.user import repository as user_repository


async def test_find_missing_openid_returns_none(db_session) -> None:
    assert await user_repository.find_user_by_openid(db_session, "openid-missing") is None


async def test_create_user_returns_entity_and_persists(db_session) -> None:
    created = await user_repository.create_user(db_session, "openid-001")

    assert isinstance(created, User)
    assert isinstance(created.id, int)
    assert created.openid == "openid-001"
    assert created.nickname == "学习者"
    assert created.avatar_url == ""
    assert created.total_xp == 0
    assert isinstance(created.created_at, datetime)
    assert isinstance(created.updated_at, datetime)

    fetched = await user_repository.find_user_by_openid(db_session, "openid-001")
    assert isinstance(fetched, User)
    assert fetched.id == created.id
    assert fetched.openid == "openid-001"
    assert fetched.nickname == "学习者"


async def test_get_user_by_id_returns_entity_or_none(db_session) -> None:
    created = await user_repository.create_user(db_session, "openid-002")

    user = await user_repository.get_user_by_id(db_session, created.id)
    assert isinstance(user, User)
    assert user.id == created.id
    assert user.openid == "openid-002"
    assert user.total_xp == 0

    assert await user_repository.get_user_by_id(db_session, 9_999_999) is None


async def test_update_user_profile_partial_fields(db_session) -> None:
    created = await user_repository.create_user(db_session, "openid-003")
    user_id = created.id

    # 只改昵称：头像保持默认空串
    await user_repository.update_user_profile(db_session, user_id, "新昵称", None)
    user = await user_repository.get_user_by_id(db_session, user_id)
    assert user.nickname == "新昵称"
    assert user.avatar_url == ""

    # 只改头像：昵称保持上一次的值
    await user_repository.update_user_profile(
        db_session, user_id, None, "https://example.com/a.png"
    )
    user = await user_repository.get_user_by_id(db_session, user_id)
    assert user.nickname == "新昵称"
    assert user.avatar_url == "https://example.com/a.png"

    # 两个字段都为 None：源语义为 no-op，不应抛错
    await user_repository.update_user_profile(db_session, user_id, None, None)


async def test_add_user_xp_atomic_increment(db_session) -> None:
    created = await user_repository.create_user(db_session, "openid-004")
    user_id = created.id

    await user_repository.add_user_xp(db_session, user_id, 10)
    await user_repository.add_user_xp(db_session, user_id, 5)

    user = await user_repository.get_user_by_id(db_session, user_id)
    assert user.total_xp == 15


async def test_duplicate_openid_raises_integrity_error(db_session) -> None:
    await user_repository.create_user(db_session, "openid-dup")
    with pytest.raises(IntegrityError):
        await user_repository.create_user(db_session, "openid-dup")

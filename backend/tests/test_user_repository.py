"""user_repository 集成测试：真实 PG 测试库 + 真实 AsyncSession。

覆盖源 user_repository.py 的 5 个函数及其返回 dict 契约，
并额外锁定 openid 唯一约束在 ORM 写入路径上同样生效。
"""

from __future__ import annotations

from datetime import datetime

import pytest
from sqlalchemy.exc import IntegrityError

from app.repositories import user_repository


async def test_find_missing_openid_returns_none(db_session) -> None:
    assert await user_repository.find_user_by_openid(db_session, "openid-missing") is None


async def test_create_user_contract_and_persistence(db_session) -> None:
    created = await user_repository.create_user(db_session, "openid-001")

    # 源 create_user 只返回 5 个字段
    assert set(created.keys()) == {
        "id",
        "openid",
        "nickname",
        "avatar_url",
        "total_xp",
    }
    assert isinstance(created["id"], int)
    assert created["openid"] == "openid-001"
    assert created["nickname"] == "学习者"
    assert created["avatar_url"] == ""
    assert created["total_xp"] == 0

    fetched = await user_repository.find_user_by_openid(db_session, "openid-001")
    assert fetched is not None
    assert fetched["id"] == created["id"]
    assert fetched["nickname"] == "学习者"
    assert isinstance(fetched["created_at"], datetime)
    assert isinstance(fetched["updated_at"], datetime)


async def test_get_user_by_id_brief_contract(db_session) -> None:
    created = await user_repository.create_user(db_session, "openid-002")

    brief = await user_repository.get_user_by_id(db_session, created["id"])
    assert brief is not None
    assert set(brief.keys()) == {
        "id",
        "openid",
        "nickname",
        "avatar_url",
        "total_xp",
    }
    assert brief["openid"] == "openid-002"

    assert await user_repository.get_user_by_id(db_session, 9_999_999) is None


async def test_update_user_profile_partial_fields(db_session) -> None:
    created = await user_repository.create_user(db_session, "openid-003")
    user_id = created["id"]

    # 只改昵称：头像保持默认空串
    await user_repository.update_user_profile(db_session, user_id, "新昵称", None)
    brief = await user_repository.get_user_by_id(db_session, user_id)
    assert brief["nickname"] == "新昵称"
    assert brief["avatar_url"] == ""

    # 只改头像：昵称保持上一次的值
    await user_repository.update_user_profile(
        db_session, user_id, None, "https://example.com/a.png"
    )
    brief = await user_repository.get_user_by_id(db_session, user_id)
    assert brief["nickname"] == "新昵称"
    assert brief["avatar_url"] == "https://example.com/a.png"

    # 两个字段都为 None：源语义为 no-op，不应抛错
    await user_repository.update_user_profile(db_session, user_id, None, None)


async def test_add_user_xp_atomic_increment(db_session) -> None:
    created = await user_repository.create_user(db_session, "openid-004")
    user_id = created["id"]

    await user_repository.add_user_xp(db_session, user_id, 10)
    await user_repository.add_user_xp(db_session, user_id, 5)

    brief = await user_repository.get_user_by_id(db_session, user_id)
    assert brief["total_xp"] == 15


async def test_duplicate_openid_raises_integrity_error(db_session) -> None:
    await user_repository.create_user(db_session, "openid-dup")
    with pytest.raises(IntegrityError):
        await user_repository.create_user(db_session, "openid-dup")

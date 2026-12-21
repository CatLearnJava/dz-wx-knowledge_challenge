"""密码哈希与校验工具（bcrypt）。"""

from __future__ import annotations

import bcrypt


def hash_password(password: str) -> str:
    """生成 bcrypt 哈希（每次调用随机加盐）。"""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """校验明文密码与 bcrypt 哈希；哈希格式异常或密码超长时返回 False。"""
    try:
        return bcrypt.checkpw(
            password.encode("utf-8"), password_hash.encode("utf-8")
        )
    except (ValueError, TypeError):
        return False

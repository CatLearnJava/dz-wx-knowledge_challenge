"""后台管理模块对外响应模型。"""

from __future__ import annotations

from pydantic import BaseModel


class AdminPingResponse(BaseModel):
    message: str = "pong"
    admin_id: int
    username: str

"""通用响应包装模型"""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class ApiResponse(BaseModel, Generic[T]):
    code: int = 0
    message: str = "ok"
    data: T | None = None

    @classmethod
    def success(
        cls, data: T | None = None, message: str = "ok"
    ) -> "ApiResponse[T]":
        return cls(code=0, message=message, data=data)

    @classmethod
    def error(cls, code: int, message: str) -> "ApiResponse[T]":
        return cls(code=code, message=message, data=None)


class ErrorResponse(BaseModel):
    """统一错误响应体：在 {code, message, data} 基础上增加链路追踪 trace_id。"""

    code: int
    message: str
    data: Any | None = None
    trace_id: str | None = None

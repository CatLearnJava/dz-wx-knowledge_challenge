"""通用响应包装模型"""

from typing import Any, Optional

from pydantic import BaseModel


class ApiResponse(BaseModel):
    code: int = 0
    message: str = "ok"
    data: Optional[Any] = None

    @classmethod
    def success(cls, data: Any = None, message: str = "ok") -> "ApiResponse":
        return cls(code=0, message=message, data=data)

    @classmethod
    def error(cls, code: int, message: str) -> "ApiResponse":
        return cls(code=code, message=message, data=None)


class ErrorResponse(BaseModel):
    """统一错误响应体：在 {code, message, data} 基础上增加链路追踪 trace_id。"""

    code: int
    message: str
    data: Optional[Any] = None
    trace_id: Optional[str] = None

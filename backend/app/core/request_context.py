"""请求级上下文（ContextVar），供日志与本模块读取 trace_id / user_id。

FastAPI 并发处理多个请求，普通全局变量会互相覆盖；ContextVar 保证每个请求
拥有独立上下文，且在同一请求的异步调用链中自动透传。
"""

from contextvars import ContextVar, Token

trace_id_var: ContextVar[str] = ContextVar("trace_id", default="-")
user_id_var: ContextVar[str] = ContextVar("user_id", default="-")


def set_trace_id(trace_id: str) -> Token[str]:
    return trace_id_var.set(trace_id)


def get_trace_id() -> str:
    return trace_id_var.get()


def reset_trace_id(token: Token[str]) -> None:
    trace_id_var.reset(token)


def set_user_id(user_id: str) -> Token[str]:
    return user_id_var.set(user_id)


def get_user_id() -> str:
    return user_id_var.get()


def reset_user_id(token: Token[str]) -> None:
    user_id_var.reset(token)


__all__ = [
    "trace_id_var",
    "user_id_var",
    "set_trace_id",
    "get_trace_id",
    "reset_trace_id",
    "set_user_id",
    "get_user_id",
    "reset_user_id",
]

"""统一日志配置（P1-B）。

设计目标
--------
1. 每条日志都能看出"由哪个文件的哪一行发出"：格式中包含 ``%(filename)s:%(lineno)d``。
2. 控制台输出时，**日志级别**与**文件名**带颜色，便于快速定位。
3. 颜色不硬编码在格式串里：所有 ANSI 转义码只允许以"具名枚举成员"的形式出现在
   ``Color`` 中，级别 -> 颜色的对应关系集中在 ``LEVEL_COLORS`` 映射表，换肤/改色只改一处。
4. 零第三方依赖，仅使用标准库 logging；不影响 uvicorn 自身的访问日志格式。

使用方式
--------
在应用入口（如 ``app/main.py``）尽早调用一次::

    from app.core.logging import setup_logging, get_logger

    setup_logging()
    logger = get_logger(__name__)
    logger.info("应用启动")

之后在任意业务模块中::

    from app.core.logging import get_logger
    logger = get_logger(__name__)
    logger.warning("something")

颜色开关（遵循社区约定 https://no-color.org ）
---------------------------------------------
- 设置环境变量 ``NO_COLOR=1`` 可强制关闭颜色；
- 设置 ``FORCE_COLOR=1`` 可在管道/重定向等非 TTY 场景强制开启（便于采集与测试）；
- 都不设置时，仅当 stderr 是交互式终端（TTY）才输出颜色。

日志级别
--------
显式传参 > 环境变量 ``LOG_LEVEL`` > ``settings.debug``（debug=True 用 DEBUG，否则 INFO）。
"""

from __future__ import annotations

import logging
import os
import sys
from enum import Enum
from typing import Optional, Union

from app.core.config import settings
from app.core.request_context import get_trace_id, get_user_id

__all__ = [
    "Color",
    "LEVEL_COLORS",
    "RequestContextFilter",
    "PlainLogFormatter",
    "ColoredFormatter",
    "setup_logging",
    "get_logger",
]

## 日志时间格式
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

## "文件名:行号"来源列的统一显示宽度（按明文计算，不足右侧补空格）
_LOCATION_WIDTH = 26

## 无色（文件/管道）场景使用的纯文本格式：级别固定 8 字符宽度，来源列由 Formatter 定宽
_PLAIN_FORMAT = (
    "%(asctime)s | %(levelname)-8s | trace_id=%(trace_id)s | user_id=%(user_id)s"
    " | %(location)s | %(name)s | %(message)s"
)

## 彩色场景：levelname 已在 Formatter 内"补齐宽度 + 包裹颜色"，格式串不再设宽度
_COLORED_FORMAT = (
    "%(asctime)s | %(levelname)s | trace_id=%(trace_id)s | user_id=%(user_id)s"
    " | %(location)s | %(name)s | %(message)s"
)

## 幂等标记：避免重复调用 setup_logging 时给同一个 logger 挂多个 handler 导致重复打印
_CONFIGURED_ATTR = "_dz_core_logging_configured"


class Color(str, Enum):
    """ANSI 前景色/样式的唯一来源。

    业务代码与格式串中禁止直接书写 ``"\\033[31m"`` 之类的裸转义码，
    一律通过 ``Color.RED.value`` 引用，做到"颜色值集中定义、语义化命名"。
    """

    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"

    BLACK = "\033[30m"
    RED = "\033[31m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    BLUE = "\033[34m"
    MAGENTA = "\033[35m"
    CYAN = "\033[36m"
    WHITE = "\033[37m"

    BRIGHT_BLACK = "\033[90m"
    BRIGHT_RED = "\033[91m"
    BRIGHT_GREEN = "\033[92m"
    BRIGHT_YELLOW = "\033[93m"
    BRIGHT_BLUE = "\033[94m"
    BRIGHT_MAGENTA = "\033[95m"
    BRIGHT_CYAN = "\033[96m"
    BRIGHT_WHITE = "\033[97m"

    ## 组合样式（仍然是具名常量，不是散落在格式串里的硬编码）
    BOLD_RED = "\033[1;31m"
    BOLD_YELLOW = "\033[1;33m"


## 日志级别 -> 颜色 的集中映射；想调整某一级别的颜色，只改这张表
LEVEL_COLORS: dict[int, Color] = {
    logging.DEBUG: Color.BRIGHT_BLACK,
    logging.INFO: Color.BRIGHT_GREEN,
    logging.WARNING: Color.BRIGHT_YELLOW,
    logging.ERROR: Color.RED,
    logging.CRITICAL: Color.BOLD_RED,
}

## 文件名使用的颜色；想换文件名配色只改这里
FILENAME_COLOR: Color = Color.BRIGHT_CYAN


def _build_location(record: logging.LogRecord) -> str:
    """构造定宽的"文件名:行号"来源列（按明文宽度右侧补空格）。"""
    return f"{record.filename}:{record.lineno}".ljust(_LOCATION_WIDTH)


class RequestContextFilter(logging.Filter):
    """给每条日志注入当前请求上下文的 trace_id / user_id。"""

    def filter(self, record: logging.LogRecord) -> bool:
        record.trace_id = get_trace_id()
        record.user_id = get_user_id()
        return True


class PlainLogFormatter(logging.Formatter):
    """纯文本 Formatter：无色，适用于管道重定向、日志文件等不能出现 ANSI 码的场景。"""

    def format(self, record: logging.LogRecord) -> str:
        ## 动态挂一个 location 属性供格式串使用；每次格式化都会重新计算，无状态污染
        record.location = _build_location(record)
        return super().format(record)


class ColoredFormatter(logging.Formatter):
    """给 ``levelname`` 与来源列中的 ``filename`` 着色的 Formatter（仅用于控制台）。

    注意：不能永久修改 record 的标准属性——同一条 LogRecord 可能还会被其它
    handler（例如未来的纯文本文件 handler）格式化，颜色转义码会污染文件。
    因此这里只临时替换 ``levelname``，格式化完成后在 ``finally`` 中还原；
    ``location`` 是本模块自定义的派生属性，由各 Formatter 每次自行重建。
    """

    def format(self, record: logging.LogRecord) -> str:
        original_levelname = record.levelname
        try:
            level_color = LEVEL_COLORS.get(record.levelno, Color.RESET)

            ## 先按明文补齐级别固定宽度（CRITICAL 为 8 字符，WARNING 为 7），
            ## 再整体包裹颜色，避免 ANSI 零宽转义码被计入格式宽度而造成列错位。
            record.levelname = (
                f"{level_color.value}{original_levelname:<8}{Color.RESET.value}"
            )

            ## 来源列先按明文定宽，再只给其中的文件名部分包裹颜色，
            ## 冒号与行号保持默认色，保证 "文件名:行号" 紧凑可读、整列对齐。
            plain_location = _build_location(record)
            record.location = plain_location.replace(
                record.filename,
                f"{FILENAME_COLOR.value}{record.filename}{Color.RESET.value}",
                1,
            )
            return super().format(record)
        finally:
            record.levelname = original_levelname


def _color_enabled(stream: object) -> bool:
    """按 NO_COLOR / FORCE_COLOR / TTY 的顺序决定是否启用颜色。"""
    if os.getenv("NO_COLOR") is not None:
        return False
    if os.getenv("FORCE_COLOR") is not None:
        return True
    isatty = getattr(stream, "isatty", None)
    return bool(isatty and isatty())


def _resolve_level(level: Optional[Union[int, str]]) -> int:
    """解析最终日志级别：显式参数 > LOG_LEVEL 环境变量 > debug 配置推断。"""
    if isinstance(level, int):
        return level
    if isinstance(level, str) and level.strip():
        mapped = logging.getLevelNamesMapping().get(level.strip().upper())
        if mapped is not None:
            return mapped

    env_level = os.getenv("LOG_LEVEL", "").strip().upper()
    if env_level:
        mapped = logging.getLevelNamesMapping().get(env_level)
        if mapped is not None:
            return mapped

    return logging.DEBUG if settings.debug else logging.INFO


def setup_logging(level: Optional[Union[int, str]] = None) -> logging.Logger:
    """配置并返回 ``app`` 命名空间的根 logger（幂等，可安全重复调用）。

    所有业务模块的 logger 都应通过 :func:`get_logger` 获取，它们的名字以 ``app.``
    开头，日志会沿 logger 层级向上传播到 ``app`` logger，由这里唯一的 handler 输出，
    不会与 uvicorn 自己的 ``uvicorn*`` logger/handler 产生重复行。
    """
    app_logger = logging.getLogger("app")

    if getattr(app_logger, _CONFIGURED_ATTR, False):
        return app_logger

    resolved_level = _resolve_level(level)
    app_logger.setLevel(resolved_level)
    ## 不再向 Python root logger 传播：避免未来 root 上挂载其它 handler 时重复输出
    app_logger.propagate = False

    handler = logging.StreamHandler(sys.stderr)
    handler.setLevel(logging.NOTSET)  # 级别过滤统一由 app logger 负责
    handler.addFilter(RequestContextFilter())

    if _color_enabled(sys.stderr):
        handler.setFormatter(ColoredFormatter(fmt=_COLORED_FORMAT, datefmt=_DATE_FORMAT))
    else:
        handler.setFormatter(PlainLogFormatter(fmt=_PLAIN_FORMAT, datefmt=_DATE_FORMAT))

    app_logger.addHandler(handler)
    setattr(app_logger, _CONFIGURED_ATTR, True)

    return app_logger


def get_logger(name: str) -> logging.Logger:
    """获取统一命名空间下的 logger。

    推荐始终传入 ``__name__``（在 ``app/`` 包内会得到 ``app.xxx.yyy``）。
    若误传了不带 ``app.`` 前缀的短名（例如 ``get_logger("session")``），
    会自动收敛为 ``app.session``，保证它一定走本模块配置的 handler。
    """
    if name == "app" or name.startswith("app."):
        return logging.getLogger(name)
    return logging.getLogger(f"app.{name}")

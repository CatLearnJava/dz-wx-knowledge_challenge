"""进程内滑动窗口限流器（单 worker 架构下的轻量防护）。

何时使用：同步/异步出题接口入口按身份（登录用户 / 游客 IP）限制请求频率。
局限：计数保存在当前进程内存中，服务重启会清零；多 worker 部署时各进程独立计数，
后续如有多 worker/分布式限流需求，再迁移到 Redis 等共享存储。
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable
from threading import Lock


class SlidingWindowRateLimiter:
    """按 key 维护最近 window_seconds 内允许通过的请求时间戳。"""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._records: dict[str, deque[float]] = {}
        self._lock = Lock()

    def allow(self, key: str, *, limit: int, window_seconds: float = 60.0) -> bool:
        """尝试为 key 记录一次请求；达到上限时返回 False，不记录本次被拒请求。"""
        now = self._clock()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._records.get(key)
            if bucket is None:
                bucket = deque()
                self._records[key] = bucket
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                return False
            bucket.append(now)
            return True

    def reset(self) -> None:
        """清空全部计数（测试隔离或运行期需要重载配置时使用）。"""
        with self._lock:
            self._records.clear()


quiz_generate_rate_limiter = SlidingWindowRateLimiter()


def reset_quiz_generate_rate_limiter() -> None:
    """清空出题接口限流计数；测试夹具在用例前后调用。"""
    quiz_generate_rate_limiter.reset()


__all__ = [
    "SlidingWindowRateLimiter",
    "quiz_generate_rate_limiter",
    "reset_quiz_generate_rate_limiter",
]

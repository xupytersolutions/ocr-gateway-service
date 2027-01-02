from __future__ import annotations

import time
from collections import defaultdict, deque
from dataclasses import dataclass

from fastapi import Request

from app.config import settings
from app.core.errors import AppError


class RateLimitedError(AppError):
    def __init__(self, retry_after: int):
        super().__init__(
            code="RATE_LIMITED",
            message="Too many requests",
            status_code=429,
            details=[
                {
                    "code": "RATE_LIMITED",
                    "message": "Too many requests",
                    "field": None,
                }
            ],
            headers={"Retry-After": str(retry_after)},
        )
        self.retry_after = retry_after


@dataclass
class SlidingWindowLimiter:
    max_requests: int
    window_seconds: int

    def __post_init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> int | None:
        now = time.monotonic()
        window_start = now - self.window_seconds
        bucket = self._hits[key]
        while bucket and bucket[0] < window_start:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            return max(1, int(self.window_seconds - (now - bucket[0])))
        bucket.append(now)
        return None


_global_limiter = SlidingWindowLimiter(
    settings.rate_limit_requests, settings.rate_limit_window_seconds
)
_key_limiters: dict[str, SlidingWindowLimiter] = {}


def _limiter_for_key(key_id: str, limit: int) -> SlidingWindowLimiter:
    limiter = _key_limiters.get(key_id)
    if limiter is None or limiter.max_requests != limit:
        limiter = SlidingWindowLimiter(limit, 60)
        _key_limiters[key_id] = limiter
    return limiter


def enforce_rate_limit(
    request: Request, *, key_id: str | None = None, key_limit: int | None = None
) -> None:
    if not settings.rate_limit_enabled:
        return
    if request.url.path in {"/health", "/ready"}:
        return

    if key_id and key_limit:
        retry = _limiter_for_key(key_id, key_limit).check(key_id)
        if retry is not None:
            raise RateLimitedError(retry)

    ip = request.client.host if request.client else "unknown"
    retry = _global_limiter.check(ip)
    if retry is not None:
        raise RateLimitedError(retry)

"""Fixed-window rate limiting and login lockout backed by Redis."""

from __future__ import annotations

import time

from app.core.errors import TooManyRequests
from app.core.redis import get_redis


async def hit(bucket: str, key: str, limit: int, window_seconds: int = 60) -> None:
    """Increment a counter; raise 429 when the limit for the current window is exceeded."""
    r = get_redis()
    window = int(time.time() // window_seconds)
    rk = f"rl:{bucket}:{key}:{window}"
    count = await r.incr(rk)
    if count == 1:
        await r.expire(rk, window_seconds + 5)
    if count > limit:
        retry = window_seconds - int(time.time() % window_seconds)
        raise TooManyRequests("Too many requests, slow down", details={"retry_after": retry})


async def is_locked(email: str) -> int:
    ttl = await get_redis().ttl(f"lock:{email.lower()}")
    return max(ttl, 0)


async def register_failure(email: str, max_failures: int, lock_minutes: int) -> bool:
    """Record a failed login; returns True if the account is now locked."""
    r = get_redis()
    key = f"fail:{email.lower()}"
    n = await r.incr(key)
    if n == 1:
        await r.expire(key, lock_minutes * 60)
    if n >= max_failures:
        await r.set(f"lock:{email.lower()}", "1", ex=lock_minutes * 60)
        await r.delete(key)
        return True
    return False


async def clear_failures(email: str) -> None:
    await get_redis().delete(f"fail:{email.lower()}")

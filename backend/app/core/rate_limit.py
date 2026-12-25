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
    async with r.pipeline(transaction=True) as pipe:  # one step, so a counter can never outlive its window
        count, _ = await pipe.incr(rk).expire(rk, window_seconds + 5).execute()
    if count > limit:
        retry = window_seconds - int(time.time() % window_seconds)
        raise TooManyRequests("Too many requests, slow down", details={"retry_after": retry})


async def begin_attempt(key: str, max_failures: int, lock_minutes: int, message: str) -> int:
    """Count a password attempt BEFORE the password is checked, so parallel guesses cannot outrun the lock.

    Returns the attempt number; raises 429 when the key is locked or its attempts are used up.
    """
    r, key = get_redis(), key.lower()
    wait = await r.ttl(f"lock:{key}")
    if wait <= 0:
        async with r.pipeline(transaction=True) as pipe:
            n, _ = await pipe.incr(f"fail:{key}").expire(f"fail:{key}", lock_minutes * 60, nx=True).execute()
        if n <= max_failures:
            return n
        wait = max(1, await r.ttl(f"fail:{key}"))
    raise TooManyRequests(message, code="account_locked", details={"retry_after": wait})


async def attempt_failed(key: str, attempt: int, max_failures: int, lock_minutes: int) -> bool:
    """Lock the key after the last allowed attempt. The counter is left to expire: deleting it here
    would hand a fresh set of attempts to requests that passed the lock check a moment earlier."""
    if attempt < max_failures:
        return False
    await get_redis().set(f"lock:{key.lower()}", "1", ex=lock_minutes * 60)
    return True


async def clear_lock(key: str) -> None:
    """After the owner has proved control of the mailbox, an attacker's guesses must not keep them out."""
    await get_redis().delete(f"fail:{key.lower()}", f"lock:{key.lower()}")


async def clear_failures(key: str) -> None:
    await get_redis().delete(f"fail:{key.lower()}")

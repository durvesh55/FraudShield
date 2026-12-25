"""Redis client. `memory://` uses an in-process fakeredis server (dev/test only; refused in production)."""

from __future__ import annotations

from redis.asyncio import Redis

from app.core.config import get_settings

_client: Redis | None = None


def get_redis() -> Redis:
    global _client
    if _client is None:
        url = get_settings().redis_url
        if url.startswith("memory://"):
            import fakeredis

            _client = fakeredis.FakeAsyncRedis(decode_responses=True)
        else:
            _client = Redis.from_url(url, decode_responses=True, health_check_interval=30)
    return _client


async def close_redis() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None

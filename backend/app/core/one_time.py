"""Single-use, expiring tokens for emailed links and for the second step of sign-in.

Only a SHA-256 of each token is stored, so reading Redis does not reveal a usable link.
"""

from __future__ import annotations

import json
import secrets
from typing import Any

from app.core.redis import get_redis
from app.core.security import sha256_hex


def _key(purpose: str, token: str) -> str:
    return f"once:{purpose}:{sha256_hex(token)}"


async def issue(purpose: str, data: dict[str, Any], ttl_seconds: int, *, owner: str | None = None) -> str:
    """With an owner, a newer token replaces the owner's previous one."""
    r, token = get_redis(), secrets.token_urlsafe(32)
    key = _key(purpose, token)
    if owner:
        previous = await r.set(f"once:{purpose}:owner:{sha256_hex(owner)}", key, ex=ttl_seconds, get=True)
        if previous:
            await r.delete(previous)
    await r.set(key, json.dumps(data), ex=ttl_seconds)
    return token


async def peek(purpose: str, token: str) -> dict[str, Any] | None:
    raw = await get_redis().get(_key(purpose, token))
    return json.loads(raw) if raw else None


async def consume(purpose: str, token: str) -> dict[str, Any] | None:
    """Read and delete in one step, so two requests cannot both use a token."""
    raw = await get_redis().getdel(_key(purpose, token))
    return json.loads(raw) if raw else None

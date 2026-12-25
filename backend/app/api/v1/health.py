from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import APIRouter, Response
from sqlalchemy import text

from app.core.logging import get_logger
from app.core.redis import get_redis
from app.db.session import session_factory

router = APIRouter(prefix="/health", tags=["health"])
log = get_logger("fraudshield.health")


def _head() -> str | None:
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[3] / "migrations"))
    return ScriptDirectory.from_config(cfg).get_current_head()


@router.get("/live")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
async def ready(response: Response) -> dict[str, Any]:
    """Public, so failures are reported without internal detail; the cause goes to the log."""
    checks: dict[str, dict[str, Any]] = {}

    async def check(name: str, probe) -> None:
        t = time.perf_counter()
        try:
            ok = await probe()
        except Exception as exc:
            log.error("health check failed", extra={"fields": {"check": name, "error": type(exc).__name__}})
            ok = False
        checks[name] = {"ok": bool(ok), "latency_ms": round((time.perf_counter() - t) * 1000, 1)}

    async def database() -> bool:
        async with session_factory()() as db:
            return await db.scalar(text("SELECT 1")) == 1

    async def migrations() -> bool:
        async with session_factory()() as db:
            return await db.scalar(text("SELECT version_num FROM alembic_version")) == _head()

    await check("database", database)
    await check("migrations", migrations)
    await check("redis", lambda: get_redis().ping())
    ok = all(c["ok"] for c in checks.values())
    response.status_code = 200 if ok else 503
    return {"status": "ok" if ok else "degraded", "checks": checks}

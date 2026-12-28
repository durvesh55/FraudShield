"""Starts the API for browser tests on a freshly seeded test database.

    python scripts/serve_e2e.py [port]

Wipes the database named by FS_TEST_DATABASE_ADMIN_URL, so it refuses any name not ending in _test.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]
PASSWORD = "E2e-Demo-Passw0rd"  # known to frontend/e2e; only ever used on the throwaway test database


class _Env(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FS_", env_file=ROOT / ".env", extra="ignore")
    test_database_url: str
    test_database_admin_url: str


async def wipe(url: str) -> None:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.db.base import TENANT_TABLES

    engine = create_async_engine(url)
    async with engine.begin() as db:
        await db.execute(text("TRUNCATE organizations, users, " + ", ".join(TENANT_TABLES) + " CASCADE"))
    await engine.dispose()


def main() -> None:
    env = _Env()
    for url in (env.test_database_url, env.test_database_admin_url):
        if not url.rsplit("/", 1)[-1].endswith("_test"):
            raise SystemExit("Refusing to run: the test database name must end in _test")
    port = sys.argv[1] if len(sys.argv) > 1 else "8011"
    data = Path(tempfile.gettempdir()) / "fraudshield-e2e"  # frontend/e2e reads saved emails from here
    shutil.rmtree(data, ignore_errors=True)
    os.environ.update({
        "FS_ENV": "test", "FS_DATABASE_URL": env.test_database_url,
        "FS_DATABASE_ADMIN_URL": env.test_database_admin_url, "FS_REDIS_URL": "memory://",
        "FS_JWT_SECRET": "e2e-secret-e2e-secret-e2e-secret-0123", "FS_COOKIE_SECURE": "false",
        "FS_LOGIN_RATE_PER_MINUTE": "1000", "FS_SEED_DEMO_PASSWORD": PASSWORD,
        "FS_DATA_DIR": str(data), "FS_PUBLIC_URL": "http://127.0.0.1:4174",
        "FS_DEMO_VISITOR_EMAIL": "viewer@meridian.example",
    })
    sys.path.insert(0, str(ROOT))
    os.chdir(ROOT)
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)  # noqa: S603
    asyncio.run(wipe(env.test_database_admin_url))
    subprocess.run([sys.executable, "scripts/seed_demo.py", "--quick"], check=True)  # noqa: S603

    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=int(port), access_log=False)


if __name__ == "__main__":
    main()

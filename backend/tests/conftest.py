"""Tests run against real PostgreSQL (FS_TEST_DATABASE_URL), because tenant isolation depends on RLS."""

from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path

import pytest
from pydantic_settings import BaseSettings, SettingsConfigDict


class _TestEnv(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FS_", env_file=".env", extra="ignore")
    test_database_url: str
    test_database_admin_url: str


_env = _TestEnv()
if not _env.test_database_url.rsplit("/", 1)[-1].endswith("_test"):
    raise RuntimeError("Refusing to run: FS_TEST_DATABASE_URL must name a database ending in _test")
os.environ.update({
    "FS_ENV": "test", "FS_DATABASE_URL": _env.test_database_url,
    "FS_DATABASE_ADMIN_URL": _env.test_database_admin_url, "FS_MIGRATION_URL": _env.test_database_admin_url,
    "FS_REDIS_URL": "memory://", "FS_JWT_SECRET": "test-secret-test-secret-test-secret-0123",
    "FS_COOKIE_SECURE": "false", "FS_LOGIN_RATE_PER_MINUTE": "10000", "FS_LOG_LEVEL": "CRITICAL",
})

import httpx  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from app.core import redis as redis_mod  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.base import TENANT_TABLES, utcnow  # noqa: E402
from app.db.session import TenantSyncSession, dispose_engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import AccountDevice, BankAccount, Beneficiary, Organization, User, UserRole  # noqa: E402
from app.services.auth import bind_context  # noqa: E402
from app.services.detection_config import ensure_rules  # noqa: E402
from app.simulator import runner  # noqa: E402

PASSWORD = "Correct-Horse-42"
_HASH = hash_password(PASSWORD)
ROLES = ("org_admin", "security_manager", "soc_analyst", "auditor", "viewer")


@pytest.fixture(scope="session", autouse=True)
def _migrated() -> None:
    # env.py calls asyncio.run, so migrate from a plain thread with no running loop.
    import threading

    from alembic import command
    from alembic.config import Config

    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "migrations"))
    errors: list[BaseException] = []

    def run() -> None:
        try:
            command.upgrade(cfg, "head")
        except BaseException as exc:
            errors.append(exc)

    t = threading.Thread(target=run)
    t.start()
    t.join()
    if errors:
        raise errors[0]


@pytest.fixture(scope="session")
async def owner() -> AsyncIterator[async_sessionmaker]:
    engine = create_async_engine(_env.test_database_admin_url)
    yield async_sessionmaker(engine, expire_on_commit=False, sync_session_class=TenantSyncSession)
    await engine.dispose()


@pytest.fixture(autouse=True)
async def _clean(owner, tmp_path) -> AsyncIterator[None]:
    async with owner() as db:
        await db.execute(text("TRUNCATE organizations, users, " + ", ".join(TENANT_TABLES) + " CASCADE"))
        await db.commit()
    get_settings().data_dir = tmp_path
    await redis_mod.get_redis().flushall()
    yield
    await runner.shutdown()


@pytest.fixture(scope="session", autouse=True)
async def _teardown() -> AsyncIterator[None]:
    yield
    await redis_mod.close_redis()
    await dispose_engine()


class Tenant:
    """One organization with a user per role, one account and one long-standing beneficiary."""

    def __init__(self, slug: str) -> None:
        self.slug, self.org_id = slug, uuid.uuid4()
        self.users: dict[str, uuid.UUID] = {r: uuid.uuid4() for r in ROLES}
        self.account_id, self.beneficiary_id = uuid.uuid4(), uuid.uuid4()
        self.account_ref = f"{slug.upper()}-1"
        self.tokens: dict[str, str] = {}

    def email(self, role: str) -> str:
        return f"{role}@{self.slug}.example"


@pytest.fixture
async def make_tenant(owner):
    async def make(slug: str) -> Tenant:
        t = Tenant(slug)
        async with owner() as db:
            await bind_context(db, org_id=t.org_id, user_id=None)
            db.add(Organization(id=t.org_id, name=f"{slug} bank", slug=slug, settings={"alert_threshold": 60}))
            await db.flush()
            role_ids = {code: rid for code, rid in (await db.execute(text("SELECT code, id FROM roles"))).all()}
            for role, uid in t.users.items():
                db.add(User(id=uid, email=t.email(role), full_name=f"{role} {slug}", password_hash=_HASH,
                            password_changed_at=utcnow() - timedelta(days=1)))
            await db.flush()
            for role, uid in t.users.items():
                db.add(UserRole(user_id=uid, organization_id=t.org_id, role_id=role_ids[role]))
            db.add(BankAccount(id=t.account_id, organization_id=t.org_id, account_ref=t.account_ref,
                               account_number_masked="XXXXXXXX1234", holder_name=f"Holder {slug}", is_simulated=True,
                               baseline={"avg_amount": 5000, "daily_value": 8000, "active_start": 8,
                                         "active_end": 21, "sample_size": 50,
                                         "computed_at": utcnow().isoformat()}))
            await db.flush()
            db.add(Beneficiary(id=t.beneficiary_id, organization_id=t.org_id, account_id=t.account_id,
                               name="Old Payee", bank_name="Bank", ifsc="HDFC0001234",
                               account_number_masked="XXXXXXXX9999", added_at=utcnow() - timedelta(days=200)))
            for kind, value in (("device", "known-device"), ("ip_prefix", "10.1.1.0/24")):
                db.add(AccountDevice(organization_id=t.org_id, account_id=t.account_id, kind=kind, value=value,
                                     first_seen=utcnow() - timedelta(days=100)))
            await ensure_rules(db, t.org_id)
            await db.commit()
        return t

    return make


@pytest.fixture
async def acme(make_tenant) -> Tenant:
    return await make_tenant("acme")


@pytest.fixture
async def rival(make_tenant) -> Tenant:
    return await make_tenant("rival")


class Api:
    """HTTP client signed in as one role of one tenant."""

    def __init__(self, http: httpx.AsyncClient, token: str | None = None) -> None:
        self.http, self.token = http, token

    async def __call__(self, method: str, path: str, **kw) -> httpx.Response:
        headers = kw.pop("headers", {})
        if self.token:
            headers = {"Authorization": f"Bearer {self.token}", **headers}
        return await self.http.request(method, f"/api/v1{path}", headers=headers, **kw)

    async def ok(self, method: str, path: str, **kw):
        r = await self(method, path, **kw)
        assert r.is_success, f"{method} {path} -> {r.status_code} {r.text}"
        return r.json() if r.content and "json" in r.headers.get("content-type", "") else r


@pytest.fixture
async def http() -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest.fixture
async def anon(http) -> Api:
    return Api(http)


@pytest.fixture
async def sign_in(http):
    async def go(tenant: Tenant, role: str = "soc_analyst") -> Api:
        r = await http.post("/api/v1/auth/login", json={"email": tenant.email(role), "password": PASSWORD})
        assert r.status_code == 200, r.text
        return Api(http, r.json()["access_token"])

    return go


async def wait_for(predicate, seconds: float = 15.0):
    end = asyncio.get_running_loop().time() + seconds
    while asyncio.get_running_loop().time() < end:
        if value := await predicate():
            return value
        await asyncio.sleep(0.05)
    raise AssertionError("condition was not met in time")

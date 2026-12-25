"""Async engine/session factory with tenant context for PostgreSQL Row-Level Security.

Every transaction that begins on a session carrying `info["org_id"]` (and/or `info["user_id"]`)
first runs `set_config('app.current_org_id', ..., true)`. The setting is transaction-local, so
it can never leak to another request through the connection pool, and it is re-applied
automatically after every commit.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session

from app.core.config import get_settings


class TenantSyncSession(Session):
    pass


@event.listens_for(TenantSyncSession, "after_begin")
def _apply_tenant_context(session: Session, _transaction, connection) -> None:
    org = session.info.get("org_id")
    user = session.info.get("user_id")
    connection.execute(
        text("SELECT set_config('app.current_org_id', :org, true), set_config('app.current_user_id', :usr, true)"),
        {"org": str(org) if org else "", "usr": str(user) if user else ""},
    )


_engine: AsyncEngine | None = None
_factory: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    global _engine, _factory
    if _engine is None:
        s = get_settings()
        _engine = create_async_engine(s.database_url, pool_size=s.db_pool_size, max_overflow=10,
                                      pool_pre_ping=True)
        _factory = async_sessionmaker(_engine, expire_on_commit=False, sync_session_class=TenantSyncSession)
    return _engine


def session_factory() -> async_sessionmaker[AsyncSession]:
    get_engine()
    assert _factory is not None
    return _factory


async def dispose_engine() -> None:
    global _engine, _factory
    if _engine is not None:
        await _engine.dispose()
    _engine, _factory = None, None


@asynccontextmanager
async def tenant_session(org_id: uuid.UUID | None, user_id: uuid.UUID | None = None) -> AsyncIterator[AsyncSession]:
    """Open a session bound to a tenant (used by background tasks such as the simulator)."""
    async with session_factory()() as session:
        session.info["org_id"] = org_id
        session.info["user_id"] = user_id
        yield session


async def get_db() -> AsyncIterator[AsyncSession]:
    """Unscoped session (no tenant). RLS-protected tables return no rows through it."""
    async with session_factory()() as session:
        yield session

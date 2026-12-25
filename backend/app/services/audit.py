"""Append-only, hash-chained audit trail (one chain per organization)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import ClientInfo, Principal
from app.core.security import sha256_hex
from app.db.base import utcnow
from app.models import AuditLog

GENESIS = "0" * 64


def _digest(prev_hash: str, *, org_id: uuid.UUID, actor_id: uuid.UUID | None, actor_email: str | None,
            action: str, target_type: str | None, target_id: str | None, ip: str | None,
            user_agent: str | None, details: dict[str, Any], created_at: datetime) -> str:
    body = json.dumps(
        [prev_hash, str(org_id), str(actor_id) if actor_id else None, actor_email, action, target_type,
         target_id, ip, user_agent, details, int(created_at.timestamp() * 1_000_000)],
        sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return sha256_hex(body)


async def record(db: AsyncSession, *, org_id: uuid.UUID, action: str, actor_id: uuid.UUID | None = None,
                 actor_email: str | None = None, target_type: str | None = None,
                 target_id: Any = None, client: ClientInfo | None = None,
                 details: dict[str, Any] | None = None) -> AuditLog:
    # Serialize writers of this chain; the lock is released when the transaction ends.
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('audit:' || :org, 0))"),
                     {"org": str(org_id)})
    await db.flush()
    prev = await db.scalar(select(AuditLog.hash).where(AuditLog.organization_id == org_id)
                           .order_by(AuditLog.seq.desc()).limit(1)) or GENESIS
    now = utcnow()
    clean = json.loads(json.dumps(details or {}, default=str))
    fields: dict[str, Any] = {
        "actor_id": actor_id, "actor_email": actor_email, "action": action, "target_type": target_type,
        "target_id": str(target_id) if target_id is not None else None, "details": clean, "created_at": now,
        "user_agent": client.user_agent if client else None,
    }
    ip = client.ip if client else None
    row = AuditLog(organization_id=org_id, ip_address=ip, prev_hash=prev,
                   hash=_digest(prev, org_id=org_id, ip=ip, **fields), **fields)
    db.add(row)
    await db.flush()
    return row


async def by(db: AsyncSession, who: Principal, action: str, target_type: str | None = None,
             target_id: Any = None, **details: Any) -> AuditLog:
    """Record an action performed by the signed-in principal."""
    return await record(db, org_id=who.org_id, action=action, actor_id=who.user_id,
                        actor_email=who.user.email, target_type=target_type, target_id=target_id,
                        client=who.client, details=details)


async def verify_chain(db: AsyncSession, org_id: uuid.UUID) -> dict[str, Any]:
    """Recompute every hash. Detects edits, reordering and deletions inside the chain.

    Removing the newest entries cannot be detected from the table alone; `head_hash` is returned
    so it can be anchored in an external system.
    """
    prev, checked = GENESIS, 0
    rows = await db.stream_scalars(select(AuditLog).where(AuditLog.organization_id == org_id)
                                   .order_by(AuditLog.seq).execution_options(yield_per=500))
    async for r in rows:
        expected = _digest(prev, org_id=org_id, actor_id=r.actor_id, actor_email=r.actor_email,
                           action=r.action, target_type=r.target_type, target_id=r.target_id,
                           ip=r.ip_address, user_agent=r.user_agent, details=r.details,
                           created_at=r.created_at)
        if r.prev_hash != prev or r.hash != expected:
            return {"valid": False, "checked": checked, "broken_at": str(r.id), "head_hash": None}
        prev, checked = r.hash, checked + 1
    return {"valid": True, "checked": checked, "broken_at": None, "head_hash": prev}

"""Keys for systems that send events. A key can send events for one organization and do nothing else.

A key looks like fsk_<organization id>_<random secret>. The id only says where to look: row-level security hides
every key until an organization is bound, and nothing is trusted until the hash of the whole key matches there.
"""

from __future__ import annotations

import re
import secrets
import uuid
from datetime import timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import ClientInfo, Principal
from app.core.errors import Conflict, NotFound, Unauthorized
from app.core.security import sha256_hex
from app.db.base import utcnow
from app.models import ApiKey, Organization
from app.services import audit

PREFIX = "fsk_"
MAX_KEYS = 20
_FORMAT = re.compile(r"fsk_([0-9a-f]{32})_[A-Za-z0-9_-]{43}")


async def listing(db: AsyncSession) -> list[ApiKey]:
    return list(await db.scalars(select(ApiKey).where(ApiKey.revoked_at.is_(None))
                                 .order_by(ApiKey.created_at.desc())))


async def create(db: AsyncSession, who: Principal, name: str, days: int | None) -> tuple[ApiKey, str]:
    """Returns the key itself once; only its hash is stored."""
    # Lock the organization so that parallel requests cannot pass the limit together.
    await db.scalar(select(Organization.id).where(Organization.id == who.org_id).with_for_update())
    if await db.scalar(select(func.count()).select_from(ApiKey).where(ApiKey.revoked_at.is_(None))) >= MAX_KEYS:
        raise Conflict(f"An organization can have {MAX_KEYS} keys. Revoke one first", code="too_many_keys")
    secret = f"{PREFIX}{who.org_id.hex}_{secrets.token_urlsafe(32)}"
    row = ApiKey(id=uuid.uuid4(), organization_id=who.org_id, name=name, last4=secret[-4:],
                 key_hash=sha256_hex(secret), created_by_id=who.user_id,
                 expires_at=utcnow() + timedelta(days=days) if days else None)
    db.add(row)
    await audit.by(db, who, "api_key.created", "api_key", row.id, name=name, last4=row.last4,
                   expires_at=row.expires_at)
    await db.commit()
    return row, secret


async def revoke(db: AsyncSession, who: Principal, key_id: uuid.UUID) -> None:
    row = await db.scalar(select(ApiKey).where(ApiKey.id == key_id, ApiKey.revoked_at.is_(None)).with_for_update())
    if row is None:
        raise NotFound("API key not found")
    row.revoked_at = utcnow()
    await audit.by(db, who, "api_key.revoked", "api_key", row.id, name=row.name, last4=row.last4)
    await db.commit()


async def authenticate(db: AsyncSession, secret: str, client: ClientInfo) -> Organization:
    """Binds the session to the key's organization, or refuses without saying why."""
    refused = Unauthorized("Invalid, expired or revoked API key", code="invalid_api_key")
    match = _FORMAT.fullmatch(secret)
    if match is None:
        raise refused
    db.info["org_id"], db.info["user_id"] = uuid.UUID(match[1]), None
    now = utcnow()
    row = await db.scalar(select(ApiKey).where(
        ApiKey.key_hash == sha256_hex(secret), ApiKey.revoked_at.is_(None),
        or_(ApiKey.expires_at.is_(None), ApiKey.expires_at > now)))
    if row is None:
        db.info["org_id"] = None
        raise refused
    organization = await db.scalar(select(Organization).where(Organization.id == row.organization_id))
    # Once a minute is enough to show a key is in use. Committed now, so it is kept if the event is refused.
    if row.last_used_at is None or now - row.last_used_at > timedelta(minutes=1):
        await db.execute(update(ApiKey).where(ApiKey.id == row.id).values(last_used_at=now, last_used_ip=client.ip)
                         .execution_options(synchronize_session=False))
        await db.commit()
    return organization

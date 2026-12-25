"""Adding people to an organization. Nobody has an account until they open the emailed link themselves, so an
admin can neither claim someone else's address nor learn whether it already has an account.

The pending entry decides: cancelling removes it, and a link without one is refused.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import ClientInfo, Principal
from app.core import one_time, rate_limit
from app.core.config import get_settings
from app.core.errors import AppError, Conflict, NotFound
from app.core.permissions import P, permissions_for
from app.core.redis import get_redis
from app.core.security import hash_password
from app.db.base import utcnow
from app.db.session import session_factory
from app.models import Role, User, UserRole
from app.services import audit, auth, mail
from app.services.recovery import link, may_email

TTL = 72 * 3600
PER_ORGANIZATION_PER_HOUR = 30


def _key(org_id: uuid.UUID) -> str:
    return f"invitations:{org_id}"


def _expired() -> AppError:
    return AppError("This invitation has expired, was cancelled or was already used", code="link_expired")


async def pending(org_id: uuid.UUID) -> list[dict[str, Any]]:
    r, rows = get_redis(), []
    for email, raw in (await r.hgetall(_key(org_id))).items():
        entry = json.loads(raw)
        if datetime.fromisoformat(entry["expires_at"]) <= utcnow():
            await r.hdel(_key(org_id), email)
        else:
            rows.append(entry)
    return sorted(rows, key=lambda e: e["expires_at"], reverse=True)


async def invite(db: AsyncSession, who: Principal, *, email: str, full_name: str, role: str) -> dict[str, Any]:
    """The answer is the same whether or not the address has an account elsewhere."""
    if not get_settings().mail_available:
        raise AppError("This installation cannot send email. Ask its operator to add the person",
                       code="mail_unavailable", status_code=409)
    await rate_limit.hit("invite", str(who.org_id), PER_ORGANIZATION_PER_HOUR, 3600)
    member = await db.scalar(select(UserRole.id).join(User, User.id == UserRole.user_id)
                             .where(UserRole.organization_id == who.org_id, User.email == email))
    if member:  # admins can already see this in the list of members
        raise Conflict("This person is already in your organization", code="already_member")
    entry = {"email": email, "full_name": full_name, "role": role,
             "expires_at": (utcnow() + timedelta(seconds=TTL)).isoformat()}
    await audit.by(db, who, "user.invited", "user", None, email=email, role=role)
    await db.commit()
    r = get_redis()
    await r.hset(_key(who.org_id), email.lower(), json.dumps(entry))
    await r.expire(_key(who.org_id), TTL)
    return entry


async def deliver(org_id: uuid.UUID, inviter_id: uuid.UUID, inviter_email: str, email: str) -> None:
    """Runs after the response. The message repeats nothing the inviter typed; their address was confirmed."""
    if not await may_email("invite", email):
        return
    async with session_factory()() as db:
        exists = await db.scalar(select(User.id).where(User.email == email))
    if exists:
        await mail.send(email, "You were invited to FraudShield",
                        f"{inviter_email} invited this address to their organization, but it already has a "
                        f"FraudShield account, so nothing has changed.\n\nTo join them, ask for an invitation to a "
                        f"different address.")
        return
    token = await one_time.issue("invite", {"org": str(org_id), "by": str(inviter_id), "email": email}, TTL,
                                 owner=f"{org_id}:{email.lower()}")
    await mail.send(email, "You were invited to FraudShield",
                    f"{inviter_email} invited you to join their organization. Choose a password to accept. The link "
                    f"works once, for 3 days:\n{link('/invitation', token)}\n\nIf you do not know this person, ignore "
                    f"this message and no account will be created.")


async def cancel(db: AsyncSession, who: Principal, email: str) -> None:
    if not await get_redis().hdel(_key(who.org_id), email.lower()):
        raise NotFound("Invitation not found")
    await audit.by(db, who, "user.invitation_cancelled", "user", None, email=email)
    await db.commit()


async def _load(db: AsyncSession, data: dict[str, Any] | None) -> tuple[uuid.UUID, dict[str, Any], UserRole, Role]:
    """The invitation behind a link, provided it still stands and the inviter may still add people."""
    if data is None:
        raise _expired()
    org_id = uuid.UUID(data["org"])
    raw = await get_redis().hget(_key(org_id), data["email"].lower())
    entry = json.loads(raw) if raw else None
    if entry is None or datetime.fromisoformat(entry["expires_at"]) <= utcnow():
        raise _expired()
    await auth.bind_context(db, org_id=org_id, user_id=None)
    inviter = await db.scalar(select(UserRole).where(UserRole.organization_id == org_id,
                                                     UserRole.user_id == uuid.UUID(data["by"])))
    if (inviter is None or not inviter.is_active or not inviter.user.is_active
            or P.USERS_MANAGE not in permissions_for(inviter.role.code)):
        raise _expired()
    role = await db.scalar(select(Role).where(Role.code == entry["role"]))
    return org_id, entry, inviter, role


async def describe(db: AsyncSession, token: str) -> dict[str, str]:
    _, entry, inviter, role = await _load(db, await one_time.peek("invite", token))
    return {"organization_name": inviter.organization.name, "role_name": role.name, "email": entry["email"]}


async def accept(db: AsyncSession, token: str, password: str, client: ClientInfo) -> auth.IssuedSession:
    org_id, entry, inviter, role = await _load(db, await one_time.consume("invite", token))
    invited_by = inviter.user.email
    password_hash = await asyncio.to_thread(hash_password, password)
    if not await get_redis().hdel(_key(org_id), entry["email"].lower()):  # cancelled a moment ago
        raise _expired()
    taken = Conflict("This email address already has an account. Sign in instead", code="email_unavailable")
    if await db.scalar(select(User.id).where(User.email == entry["email"])):
        raise taken
    try:
        user = await add_member(db, org_id, role, email=entry["email"], full_name=entry["full_name"],
                                password_hash=password_hash)
        await audit.record(db, org_id=org_id, action="user.created", actor_id=user.id, actor_email=user.email,
                           target_type="user", target_id=user.id, client=client,
                           details={"email": user.email, "role": role.code, "invited_by": invited_by})
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise taken from exc
    return await auth.finish_login(db, user, client)


async def add_member(db: AsyncSession, org_id: uuid.UUID, role: Role, *, email: str, full_name: str,
                     password_hash: str) -> User:
    """The caller has bound the organization, records the audit entry and commits."""
    user = User(id=uuid.uuid4(), email=email, full_name=full_name, password_hash=password_hash)
    db.add(user)
    await db.flush()
    db.add(UserRole(user_id=user.id, organization_id=org_id, role_id=role.id))
    await db.flush()
    return user

"""Forgotten passwords and organization registration, both confirmed through an emailed link.

The public endpoints answer the same way whether or not an address has an account. All the work that could
differ happens after the response has been sent.
"""

from __future__ import annotations

import asyncio
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import ClientInfo
from app.core import one_time, rate_limit
from app.core.config import get_settings
from app.core.errors import AppError, Conflict, NotFound, TooManyRequests
from app.core.security import hash_password
from app.db.base import utcnow
from app.db.session import session_factory
from app.models import User
from app.services import audit, auth, mail, organizations

RESET_TTL, REGISTER_TTL = 30 * 60, 24 * 3600
EMAILS_PER_HOUR = 3
_FOOTER = "\n\nFraudShield sends this message only when someone asks for it on the website."


def _link(path: str, token: str) -> str:
    # The token sits in the fragment, which browsers never send to a server or in a Referer header.
    return f"{get_settings().public_url.rstrip('/')}{path}#{token}"


def require_registration() -> None:
    if not get_settings().registration_available:
        raise NotFound("Registration is not open on this installation", code="registration_closed")


def require_mail() -> None:
    if not get_settings().mail_available:
        raise AppError("This installation cannot send email. Ask your administrator to reset your password",
                       code="mail_unavailable", status_code=409)


async def _may_email(kind: str, email: str) -> bool:
    """Protects an address from being flooded. Refusals are silent: saying so would reveal earlier requests."""
    try:
        await rate_limit.hit(f"mail-{kind}", email.lower(), EMAILS_PER_HOUR, 3600)
    except TooManyRequests:
        return False
    return True


async def request_reset(email: str, client: ClientInfo) -> None:
    if not await _may_email("reset", email):
        return
    async with session_factory()() as db:
        user = await db.scalar(select(User).where(User.email == email))
        if user is None or not user.is_active:
            return
        await auth.bind_context(db, org_id=None, user_id=user.id)
        memberships = await auth.active_memberships(db, user.id)
        if not memberships:
            return
        org_id = memberships[0].organization_id
        await auth.bind_context(db, org_id=org_id, user_id=user.id)
        await audit.record(db, org_id=org_id, action="auth.password_reset_requested", actor_id=user.id,
                           actor_email=user.email, client=client)
        await db.commit()
        token = await one_time.issue("reset", {"user": str(user.id), "since": user.password_changed_at.isoformat()},
                                     RESET_TTL, owner=str(user.id))
        await mail.send(user.email, "Reset your FraudShield password",
                        f"Someone asked to reset the password for this address.\n\nChoose a new password here. The "
                        f"link works once, for 30 minutes:\n{_link('/reset-password', token)}\n\nIf this was not "
                        f"you, ignore this message. Your password has not changed.{_FOOTER}")


async def reset_password(db: AsyncSession, token: str, password: str, client: ClientInfo) -> str:
    """Sets the password, ends every session and returns the address to notify. Two-factor sign-in stays on."""
    expired = AppError("This link has expired or was already used. Ask for a new one", code="link_expired")
    data = await one_time.consume("reset", token)
    if data is None:
        raise expired
    new_hash = await asyncio.to_thread(hash_password, password)
    user = await db.scalar(select(User).where(User.id == uuid.UUID(data["user"])).with_for_update())
    if user is None or not user.is_active or user.password_changed_at.isoformat() != data["since"]:
        raise expired
    await auth.bind_context(db, org_id=None, user_id=user.id)
    memberships = await auth.active_memberships(db, user.id)
    if not memberships:
        raise expired
    user.password_hash, user.password_changed_at = new_hash, utcnow()
    await auth.end_all_sessions(db, user.id)
    await rate_limit.clear_lock(user.email)
    org_id = memberships[0].organization_id
    await auth.bind_context(db, org_id=org_id, user_id=user.id)
    await audit.record(db, org_id=org_id, action="auth.password_reset", actor_id=user.id, actor_email=user.email,
                       client=client)
    await db.commit()
    return user.email


async def notify(email: str, what: str) -> None:
    await mail.send(email, f"FraudShield: {what}",
                    f"{what} on your FraudShield account.\n\nIf this was not you, reset your password at once and "
                    f"tell your organization's administrator.")


async def request_registration(organization: str, timezone: str, full_name: str, email: str) -> None:
    """Nothing typed into the form is repeated in the message, so it cannot be used to send text to strangers."""
    if not await _may_email("register", email):
        return
    async with session_factory()() as db:
        exists = await db.scalar(select(User.id).where(User.email == email))
    if exists:
        await mail.send(email, "You already have a FraudShield account",
                        f"Someone tried to register a new organization with this address, which already has an "
                        f"account.\n\nSign in, or reset your password if you have forgotten it:\n"
                        f"{get_settings().public_url.rstrip('/')}/login{_FOOTER}")
        return
    token = await one_time.issue("register", {"organization": organization, "timezone": timezone,
                                              "full_name": full_name, "email": email},
                                 REGISTER_TTL, owner=email.lower())
    await mail.send(email, "Finish registering your organization with FraudShield",
                    f"Choose a password to create your organization. The link works once, for 24 hours:\n"
                    f"{_link('/register/confirm', token)}\n\nIf you did not ask for this, ignore this message and "
                    f"nothing will be created.{_FOOTER}")


async def complete_registration(db: AsyncSession, token: str, password: str, client: ClientInfo) -> auth.IssuedSession:
    data = await one_time.consume("register", token)
    if data is None:
        raise AppError("This link has expired or was already used. Register again", code="link_expired")
    password_hash = await asyncio.to_thread(hash_password, password)
    taken = Conflict("This email address already has an account. Sign in instead", code="email_unavailable")
    if await db.scalar(select(User.id).where(User.email == data["email"])):
        raise taken
    try:
        _, user_id = await organizations.create(
            db, name=data["organization"], slug=organizations.make_slug(data["organization"]),
            timezone=data["timezone"], email=data["email"], full_name=data["full_name"],
            password_hash=password_hash, by_operator=False, client=client)
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise taken from exc
    user = await db.scalar(select(User).where(User.id == user_id))
    return await auth.finish_login(db, user, client)



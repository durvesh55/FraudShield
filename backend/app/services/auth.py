"""Sign-in, refresh-token rotation, organization switching and session management."""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import ClientInfo, Principal, may_demo
from app.core import mfa, one_time, rate_limit
from app.core.config import get_settings
from app.core.errors import AppError, Conflict, Forbidden, Unauthorized
from app.core.logging import get_logger
from app.core.permissions import permissions_for
from app.core.redis import get_redis
from app.core.security import (
    DEMO_PREFIX,
    create_access_token,
    hash_password,
    needs_rehash,
    new_csrf_token,
    new_refresh_token,
    sha256_hex,
    verify_password,
)
from app.db.base import utcnow
from app.models import RefreshToken, User, UserRole
from app.schemas.identity import (
    MembershipOut,
    MeOut,
    MfaChallengeOut,
    MfaSetupOut,
    OrganizationOut,
    OrgSettings,
    SessionOut,
    TokenOut,
)
from app.services import audit

log = get_logger("fraudshield.auth")
# Two tabs may refresh with the same cookie at once. Inside this window the loser gets a plain 401
# and retries with the new cookie; outside it, reuse is treated as token theft.
ROTATION_GRACE = timedelta(seconds=10)
MFA_CHALLENGE_TTL, MFA_SETUP_TTL = 5 * 60, 10 * 60
_BAD_LOGIN = "Incorrect email or password"


@dataclass(slots=True)
class IssuedSession:
    body: TokenOut
    refresh_token: str
    csrf_token: str


async def bind_context(db: AsyncSession, *, org_id: uuid.UUID | None, user_id: uuid.UUID | None) -> None:
    """Set RLS context for the current transaction and every later one on this session."""
    db.info["org_id"], db.info["user_id"] = org_id, user_id
    await db.execute(
        text("SELECT set_config('app.current_org_id', :org, true), set_config('app.current_user_id', :usr, true)"),
        {"org": str(org_id or ""), "usr": str(user_id or "")})


async def active_memberships(db: AsyncSession, user_id: uuid.UUID) -> list[UserRole]:
    rows = await db.scalars(select(UserRole).where(UserRole.user_id == user_id, UserRole.is_active.is_(True))
                            .order_by(UserRole.last_used_at.desc().nulls_last(), UserRole.created_at))
    return list(rows)


def organization_out(org) -> OrganizationOut:
    return OrganizationOut(id=org.id, name=org.name, slug=org.slug, country=org.country,
                           timezone=org.timezone, default_currency=org.default_currency,
                           is_demo=org.is_demo, settings=OrgSettings(**org.settings))


def me_out(current: UserRole, memberships: list[UserRole]) -> MeOut:
    u = current.user
    return MeOut(
        id=u.id, email=u.email, full_name=u.full_name, last_login_at=u.last_login_at,
        role=current.role.code, role_name=current.role.name,
        permissions=sorted(permissions_for(current.role.code)),
        organization=organization_out(current.organization),
        memberships=[MembershipOut(organization_id=m.organization_id, organization_name=m.organization.name,
                                   role=m.role.code, role_name=m.role.name)
                     for m in sorted(memberships, key=lambda m: m.organization.name)],
        mfa_enabled=u.mfa_enabled_at is not None, recovery_codes_left=len(u.mfa_recovery_hashes),
        is_demo_visitor=get_settings().is_demo_visitor(u.email))


async def me(db: AsyncSession, who: Principal) -> MeOut:
    return me_out(who.membership, await active_memberships(db, who.user_id))


async def _issue(db: AsyncSession, membership: UserRole, client: ClientInfo, *,
                 family_id: uuid.UUID | None = None, replaces: RefreshToken | None = None,
                 demo: bool = False) -> IssuedSession:
    refresh, csrf = new_refresh_token(demo), new_csrf_token()
    row = RefreshToken(
        id=uuid.uuid4(), user_id=membership.user_id, organization_id=membership.organization_id,
        token_hash=sha256_hex(refresh), csrf_hash=sha256_hex(csrf), family_id=family_id or uuid.uuid4(),
        # Rotation never extends the family: a session ends N days after sign-in.
        expires_at=(replaces.expires_at if replaces else
                    utcnow() + timedelta(days=get_settings().refresh_token_ttl_days)),
        ip_address=client.ip, user_agent=client.user_agent)
    db.add(row)
    if replaces:
        replaces.revoked_at, replaces.replaced_by_id = utcnow(), row.id
    access, ttl = create_access_token(user_id=membership.user_id, org_id=membership.organization_id,
                                      role=membership.role.code, session_id=row.family_id, demo=demo)
    body = TokenOut(access_token=access, expires_in=ttl,
                    user=me_out(membership, await active_memberships(db, membership.user_id)))
    return IssuedSession(body, refresh, csrf)


async def login(db: AsyncSession, email: str, password: str, client: ClientInfo) -> IssuedSession | MfaChallengeOut:
    s = get_settings()
    await rate_limit.hit("login", client.ip or "unknown", s.login_rate_per_minute)
    attempt = await rate_limit.begin_attempt(email, s.login_failures_before_lockout, s.lockout_minutes,
                                             "Account temporarily locked after repeated failed sign-ins")

    user = await db.scalar(select(User).where(User.email == email))
    # Argon2 is slow on purpose; a worker thread keeps other requests moving meanwhile.
    password_ok = await asyncio.to_thread(verify_password, password, user.password_hash if user else None)
    memberships: list[UserRole] = []
    if user:
        await bind_context(db, org_id=None, user_id=user.id)
        memberships = await active_memberships(db, user.id)

    if not user or not password_ok or not user.is_active or not memberships:
        locked = await rate_limit.attempt_failed(email, attempt, s.login_failures_before_lockout,
                                                 s.lockout_minutes)
        log.warning("login failed", extra={"fields": {"ip": client.ip, "locked": locked}})
        if user and memberships:
            org_id = memberships[0].organization_id
            await bind_context(db, org_id=org_id, user_id=user.id)
            await audit.record(db, org_id=org_id, action="auth.login_failed", actor_id=user.id,
                               actor_email=user.email, client=client, details={"locked": locked})
            await db.commit()
        raise Unauthorized(_BAD_LOGIN, code="invalid_credentials")

    await rate_limit.clear_failures(email)
    if needs_rehash(user.password_hash):
        user.password_hash = await asyncio.to_thread(hash_password, password)
        await db.commit()
    if user.mfa_enabled_at:
        challenge = await one_time.issue("mfa", {"user": str(user.id), "since": user.password_changed_at.isoformat()},
                                         MFA_CHALLENGE_TTL)
        return MfaChallengeOut(challenge=challenge)
    return await finish_login(db, user, client)


async def finish_login(db: AsyncSession, user: User, client: ClientInfo, *, demo: bool = False,
                       **details: object) -> IssuedSession:
    """Issues the session once every step of sign-in has succeeded."""
    await bind_context(db, org_id=None, user_id=user.id)
    memberships = await active_memberships(db, user.id)
    if not user.is_active or not memberships:
        raise Unauthorized(_BAD_LOGIN, code="invalid_credentials")
    membership = memberships[0]
    await bind_context(db, org_id=membership.organization_id, user_id=user.id)
    user.last_login_at = membership.last_used_at = utcnow()
    issued = await _issue(db, membership, client, demo=demo)
    await audit.record(db, org_id=membership.organization_id, action="auth.login", actor_id=user.id,
                       actor_email=user.email, client=client, details=details | ({"demo_visitor": True} if demo else {}))
    await db.commit()
    return issued


async def demo_login(db: AsyncSession, client: ClientInfo) -> IssuedSession:
    """Signs a visitor in to the shared demo account without a password.

    A wrong setting must not open a real account, so it has to be a viewer of demo organizations and nothing else.
    """
    s = get_settings()
    if not s.demo_visitor_email:
        raise AppError("There is no open demo here", code="not_found", status_code=404)
    await rate_limit.hit("login", client.ip or "unknown", s.login_rate_per_minute)
    user = await db.scalar(select(User).where(User.email == s.demo_visitor_email.strip()))
    memberships: list[UserRole] = []
    if user:
        await bind_context(db, org_id=None, user_id=user.id)
        memberships = await active_memberships(db, user.id)
    if not user or not memberships or not all(may_demo(m) for m in memberships):
        log.error("FS_DEMO_VISITOR_EMAIL is not an active viewer of a demo organization")
        raise AppError("The demo is not available right now", code="demo_unavailable", status_code=503)
    return await finish_login(db, user, client, demo=True)


async def _second_factor(db: AsyncSession, user_id: uuid.UUID, code: str) -> tuple[User, str | None]:
    """Checks an authenticator or recovery code and marks it used. The row lock stops one code working twice."""
    s = get_settings()
    attempt = await rate_limit.begin_attempt(f"mfa:{user_id}", s.login_failures_before_lockout, s.lockout_minutes,
                                             "Too many wrong codes. Try again later")
    user = await db.scalar(select(User).where(User.id == user_id).with_for_update()
                           .execution_options(populate_existing=True))
    method, code = None, mfa.normalise(code)
    if user and user.mfa_enabled_at and user.mfa_secret:
        if len(code) == 6:
            step = mfa.matching_step(mfa.decrypt(user.mfa_secret, user.id), code, user.mfa_last_step)
            if step is not None:
                user.mfa_last_step, method = step, "authenticator"
        elif mfa.recovery_hash(code) in user.mfa_recovery_hashes:
            used = mfa.recovery_hash(code)
            user.mfa_recovery_hashes, method = [h for h in user.mfa_recovery_hashes if h != used], "recovery_code"
    if method:
        await rate_limit.clear_failures(f"mfa:{user_id}")
    else:
        await rate_limit.attempt_failed(f"mfa:{user_id}", attempt, s.login_failures_before_lockout,
                                        s.lockout_minutes)
    return user, method


async def login_with_code(db: AsyncSession, challenge: str, code: str, client: ClientInfo) -> IssuedSession:
    await rate_limit.hit("login", client.ip or "unknown", get_settings().login_rate_per_minute)
    data = await one_time.peek("mfa", challenge)
    expired = Unauthorized("Sign-in took too long. Enter your password again", code="challenge_expired")
    if data is None:
        raise expired
    user, method = await _second_factor(db, uuid.UUID(data["user"]), code)
    if user is None or not user.mfa_enabled_at or user.password_changed_at.isoformat() != data["since"]:
        raise expired
    if method is None:
        await bind_context(db, org_id=None, user_id=user.id)
        if memberships := await active_memberships(db, user.id):
            await bind_context(db, org_id=memberships[0].organization_id, user_id=user.id)
            await audit.record(db, org_id=memberships[0].organization_id, action="auth.mfa_failed",
                               actor_id=user.id, actor_email=user.email, client=client)
            await db.commit()
        raise Unauthorized("That code is not right", code="invalid_code")
    if await one_time.consume("mfa", challenge) is None:
        raise expired
    return await finish_login(db, user, client, second_factor=method)


async def mfa_setup(db: AsyncSession, who: Principal, password: str) -> MfaSetupOut:
    """Offers a new secret. Nothing changes until a code made from it is confirmed."""
    if who.user.mfa_enabled_at:
        raise Conflict("Two-factor sign-in is already on", code="mfa_already_on")
    await confirm_password(db, who, password)
    secret = mfa.new_secret()
    await get_redis().set(f"mfa-setup:{who.user_id}", mfa.encrypt(secret, who.user_id), ex=MFA_SETUP_TTL)
    return MfaSetupOut(secret=secret, uri=mfa.otpauth_uri(secret, who.user.email))


async def mfa_enable(db: AsyncSession, who: Principal, code: str) -> list[str]:
    pending = await get_redis().get(f"mfa-setup:{who.user_id}")
    if pending is None:
        raise AppError("Setup took too long. Start again", code="setup_expired")
    step = mfa.matching_step(mfa.decrypt(pending, who.user_id), mfa.normalise(code), None)
    if step is None:
        raise AppError("That code is not right. Check that your phone's clock is set automatically",
                       code="invalid_code")
    user = await db.scalar(select(User).where(User.id == who.user_id).with_for_update()
                           .execution_options(populate_existing=True))
    if user.mfa_enabled_at:
        raise Conflict("Two-factor sign-in is already on", code="mfa_already_on")
    codes = mfa.new_recovery_codes()
    user.mfa_secret, user.mfa_enabled_at, user.mfa_last_step = pending, utcnow(), step
    user.mfa_recovery_hashes = [mfa.recovery_hash(c) for c in codes]
    await audit.by(db, who, "auth.mfa_enabled", "user", who.user_id)
    await db.commit()
    await get_redis().delete(f"mfa-setup:{who.user_id}")
    return codes


async def _confirm_both(db: AsyncSession, who: Principal, password: str, code: str) -> User:
    if not who.user.mfa_enabled_at:
        raise Conflict("Two-factor sign-in is not on", code="mfa_off")
    await confirm_password(db, who, password)
    user, method = await _second_factor(db, who.user_id, code)
    if method is None:
        await audit.by(db, who, "auth.mfa_failed", "user", who.user_id)
        await db.commit()
        raise AppError("That code is not right", code="invalid_code")
    return user


async def mfa_disable(db: AsyncSession, who: Principal, password: str, code: str) -> None:
    if any(m.organization.settings.get("require_mfa") for m in await active_memberships(db, who.user_id)):
        raise Conflict("Your organization requires two-factor sign-in", code="mfa_required_by_org")
    clear_mfa(await _confirm_both(db, who, password, code))
    await audit.by(db, who, "auth.mfa_disabled", "user", who.user_id)
    await db.commit()


def clear_mfa(user: User) -> None:
    user.mfa_secret = user.mfa_enabled_at = user.mfa_last_step = None
    user.mfa_recovery_hashes = []


async def new_recovery_codes(db: AsyncSession, who: Principal, password: str, code: str) -> list[str]:
    user, codes = await _confirm_both(db, who, password, code), mfa.new_recovery_codes()
    user.mfa_recovery_hashes = [mfa.recovery_hash(c) for c in codes]
    await audit.by(db, who, "auth.recovery_codes_replaced", "user", who.user_id)
    await db.commit()
    return codes


async def _load_refresh(db: AsyncSession, token: str | None, csrf: str | None) -> RefreshToken:
    if not token:
        raise Unauthorized("No active session", code="no_session")
    row = await db.scalar(select(RefreshToken).where(RefreshToken.token_hash == sha256_hex(token))
                          .with_for_update())
    if row is None:
        raise Unauthorized("Session is not valid", code="no_session")
    if not csrf or sha256_hex(csrf) != row.csrf_hash:
        raise Forbidden("Missing or invalid CSRF token", code="csrf_failed")
    return row


async def _deny_access(family_id: uuid.UUID) -> None:
    """Refuse access tokens already issued to a session; they would otherwise work until they expire."""
    await get_redis().set(f"deny:sid:{family_id}", "1", ex=get_settings().access_token_ttl_minutes * 60 + 5)


async def _revoke_family(db: AsyncSession, family_id: uuid.UUID) -> None:
    await _deny_access(family_id)
    await db.execute(update(RefreshToken).where(RefreshToken.family_id == family_id,
                                                RefreshToken.revoked_at.is_(None)).values(revoked_at=utcnow()))


async def rotate(db: AsyncSession, token: str | None, csrf: str | None, client: ClientInfo,
                 switch_to: uuid.UUID | None = None) -> IssuedSession:
    row = await _load_refresh(db, token, csrf)
    now = utcnow()
    await bind_context(db, org_id=row.organization_id, user_id=row.user_id)
    if row.revoked_at is not None:
        if row.replaced_by_id and now - row.revoked_at < ROTATION_GRACE:
            raise Unauthorized("Session was refreshed elsewhere", code="refresh_superseded")
        if row.replaced_by_id:
            await _revoke_family(db, row.family_id)
            await audit.record(db, org_id=row.organization_id, action="auth.refresh_reuse_detected",
                               actor_id=row.user_id, client=client, details={"family_id": row.family_id})
            await db.commit()
            log.warning("refresh token reuse detected; session family revoked")
        raise Unauthorized("Session is no longer valid", code="no_session")
    if row.expires_at <= now:
        raise Unauthorized("Session expired", code="no_session")

    org_id, memberships = switch_to or row.organization_id, await active_memberships(db, row.user_id)
    demo = token.startswith(DEMO_PREFIX)
    if demo and not all(may_demo(m) for m in memberships):
        await _revoke_family(db, row.family_id)
        await db.commit()
        raise Unauthorized("The demo is closed", code="no_session")
    membership = next((m for m in memberships if m.organization_id == org_id), None)
    if membership is None or not membership.user.is_active:
        if switch_to:
            raise AppError("Organization not found", code="not_found", status_code=404)
        raise Unauthorized("Account is not active in this organization", code="no_session")
    if switch_to:
        await bind_context(db, org_id=org_id, user_id=row.user_id)
        membership.last_used_at = now
        await audit.record(db, org_id=org_id, action="auth.switch_organization", actor_id=row.user_id,
                           actor_email=membership.user.email, client=client)
    issued = await _issue(db, membership, client, family_id=row.family_id, replaces=row, demo=demo)
    await db.commit()
    return issued


async def logout(db: AsyncSession, token: str | None, csrf: str | None, who: Principal | None,
                 client: ClientInfo) -> None:
    if who:
        await get_redis().set(f"deny:{who.jti}", "1", ex=max(1, who.token_exp - int(time.time())))
    if not token:
        return
    row = await _load_refresh(db, token, csrf)
    await bind_context(db, org_id=row.organization_id, user_id=row.user_id)
    await _revoke_family(db, row.family_id)
    email = await db.scalar(select(User.email).where(User.id == row.user_id))
    await audit.record(db, org_id=row.organization_id, action="auth.logout", actor_id=row.user_id,
                       actor_email=email, client=client)
    await db.commit()


async def confirm_password(db: AsyncSession, who: Principal, current: str) -> None:
    # Same lockout as sign-in, but under its own key: a stolen token must not be able to lock the owner out.
    s, key = get_settings(), f"password-change:{who.user_id}"
    attempt = await rate_limit.begin_attempt(key, s.login_failures_before_lockout, s.lockout_minutes,
                                             "Too many wrong passwords. Try again later")
    if not await asyncio.to_thread(verify_password, current, who.user.password_hash):
        locked = await rate_limit.attempt_failed(key, attempt, s.login_failures_before_lockout, s.lockout_minutes)
        await audit.by(db, who, "auth.password_change_failed", "user", who.user_id, locked=locked)
        await db.commit()
        raise AppError("Current password is incorrect", code="invalid_credentials")
    await rate_limit.clear_failures(key)


async def end_all_sessions(db: AsyncSession, user_id: uuid.UUID) -> None:
    for family_id in await db.scalars(select(RefreshToken.family_id).distinct().where(
            RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))):
        await _deny_access(family_id)
    await db.execute(update(RefreshToken).where(RefreshToken.user_id == user_id,
                                                RefreshToken.revoked_at.is_(None)).values(revoked_at=utcnow()))


async def change_password(db: AsyncSession, who: Principal, current: str, new: str) -> IssuedSession:
    await confirm_password(db, who, current)
    if current == new:
        raise AppError("Choose a password different from the current one", code="password_unchanged")
    who.user.password_hash = hash_password(new)
    who.user.password_changed_at = utcnow()
    await end_all_sessions(db, who.user_id)
    issued = await _issue(db, who.membership, who.client)
    await audit.by(db, who, "auth.password_changed", "user", who.user_id)
    await db.commit()
    return issued


async def sessions(db: AsyncSession, who: Principal, token: str | None) -> list[SessionOut]:
    current = sha256_hex(token) if token else None
    started = (select(RefreshToken.family_id, func.min(RefreshToken.created_at).label("t"))
               .where(RefreshToken.user_id == who.user_id).group_by(RefreshToken.family_id).subquery())
    rows = await db.execute(
        select(RefreshToken, started.c.t).join(started, started.c.family_id == RefreshToken.family_id)
        .where(RefreshToken.user_id == who.user_id, RefreshToken.revoked_at.is_(None),
               RefreshToken.expires_at > utcnow()).order_by(RefreshToken.created_at.desc()))
    return [SessionOut(id=r.family_id, ip_address=r.ip_address, user_agent=r.user_agent, signed_in_at=t,
                       last_active_at=r.created_at, current=r.token_hash == current) for r, t in rows]


async def revoke_session(db: AsyncSession, who: Principal, family_id: uuid.UUID) -> None:
    owned = await db.scalar(select(RefreshToken.id).where(RefreshToken.family_id == family_id,
                                                          RefreshToken.user_id == who.user_id).limit(1))
    if owned is None:
        raise AppError("Session not found", code="not_found", status_code=404)
    await _revoke_family(db, family_id)
    await audit.by(db, who, "auth.session_revoked", "session", family_id)
    await db.commit()

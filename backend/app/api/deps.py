"""Request dependencies: verified principal, tenant-scoped session, permission checks."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Annotated

import jwt
from fastapi import Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import rate_limit
from app.core.config import get_settings
from app.core.errors import Forbidden, Unauthorized
from app.core.permissions import P, permissions_for
from app.core.redis import get_redis
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models import Organization, User, UserRole

_bearer = HTTPBearer(auto_error=False)
Bearer = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]


@dataclass(slots=True)
class ClientInfo:
    ip: str | None = None
    user_agent: str | None = None


@dataclass(slots=True)
class Principal:
    user: User
    organization: Organization
    role: str
    membership: UserRole
    jti: str
    token_exp: int
    client: ClientInfo
    permissions: set[str] = field(default_factory=set)
    demo_session: bool = False

    @property
    def user_id(self) -> uuid.UUID:
        return self.user.id

    @property
    def org_id(self) -> uuid.UUID:
        return self.organization.id

    @property
    def is_demo_visitor(self) -> bool:
        return self.demo_session or get_settings().is_demo_visitor(self.user.email)

    def can(self, permission: P) -> bool:
        return permission.value in self.permissions


def may_demo(m: UserRole) -> bool:
    """Whether a visitor without a password may use this membership. Checked at sign-in and on every use after it,
    so closing the demo or giving the account a bigger role ends the open sessions."""
    return (get_settings().is_demo_visitor(m.user.email) and m.user.is_active and m.user.mfa_enabled_at is None
            and m.is_active and m.role.code == "viewer" and m.organization.is_demo)


def client_info(request: Request) -> ClientInfo:
    ua = request.headers.get("user-agent")
    return ClientInfo(ip=request.client.host if request.client else None, user_agent=ua[:300] if ua else None)


DbSession = Annotated[AsyncSession, Depends(get_db)]
Client = Annotated[ClientInfo, Depends(client_info)]


async def get_session_principal(
    db: DbSession, client: Client,
    creds: Bearer,
) -> Principal:
    """Verify the access token, then bind the DB session to the organization it was issued for.

    Does not apply the organization's two-factor rule. Only the routes needed to satisfy it use this directly.

    The membership row is re-read on every request, so removing a user or changing a role takes
    effect immediately rather than when the token expires.
    """
    if creds is None:
        raise Unauthorized("Authentication required")
    try:
        claims = decode_access_token(creds.credentials)
        user_id, org_id = uuid.UUID(claims["sub"]), uuid.UUID(claims["org"])
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise Unauthorized("Invalid or expired access token", code="invalid_token") from exc

    if await get_redis().exists(f"deny:{claims['jti']}", f"deny:sid:{claims['sid']}"):
        raise Unauthorized("Session has been signed out", code="invalid_token")

    db.info["org_id"], db.info["user_id"] = org_id, user_id
    membership = await db.scalar(
        select(UserRole).where(UserRole.user_id == user_id, UserRole.organization_id == org_id))
    if membership is None or not membership.is_active or not membership.user.is_active:
        raise Unauthorized("Account is not active in this organization", code="invalid_token")
    if claims["iat"] < int(membership.user.password_changed_at.timestamp()):
        raise Unauthorized("Session expired after a password change", code="invalid_token")

    demo = bool(claims.get("demo"))
    if demo and not may_demo(membership):
        raise Unauthorized("The demo is closed", code="invalid_token")

    role = membership.role.code
    who = Principal(user=membership.user, organization=membership.organization, role=role,
                    membership=membership, jti=claims["jti"], token_exp=claims["exp"], client=client,
                    permissions=permissions_for(role), demo_session=demo)
    # Demo visitors share one account, so one busy visitor must not use up everyone's allowance.
    key = f"{user_id}:{client.ip}" if who.is_demo_visitor else str(user_id)
    await rate_limit.hit("api", key, get_settings().api_rate_per_minute)
    return who


SessionUser = Annotated[Principal, Depends(get_session_principal)]


async def get_principal(principal: SessionUser) -> Principal:
    if principal.organization.settings.get("require_mfa") and principal.user.mfa_enabled_at is None:
        raise Forbidden("Your organization requires two-factor sign-in. Turn it on to continue",
                        code="mfa_setup_required")
    return principal


CurrentUser = Annotated[Principal, Depends(get_principal)]


async def get_own_account(principal: SessionUser) -> Principal:
    """For routes that change or reveal the account itself. A shared demo sign-in belongs to nobody."""
    if principal.is_demo_visitor:
        raise Forbidden("The shared demo account cannot be changed", code="demo_account")
    return principal


OwnAccount = Depends(get_own_account)


def require(*needed: P) -> Callable[..., Awaitable[Principal]]:
    async def _check(principal: CurrentUser) -> Principal:
        if any(not principal.can(p) for p in needed):
            raise Forbidden("You do not have permission to perform this action",
                            details={"required": [p.value for p in needed]})
        return principal

    return _check


@dataclass(slots=True)
class Page:
    page: int
    page_size: int

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


def pagination(page: Annotated[int, Query(ge=1, le=100_000)] = 1,
               page_size: Annotated[int, Query(ge=1, le=200)] = 25) -> Page:
    return Page(page, page_size)


Paging = Annotated[Page, Depends(pagination)]

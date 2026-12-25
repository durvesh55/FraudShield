from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Cookie, Header, Response
from fastapi.security import HTTPAuthorizationCredentials

from app.api.deps import Client, CurrentUser, DbSession, get_principal
from app.core.config import get_settings
from app.core.errors import Unauthorized
from app.schemas.identity import (
    ChangePasswordIn,
    LoginIn,
    MeOut,
    ProfileIn,
    SessionOut,
    SwitchOrgIn,
    TokenOut,
)
from app.services import audit
from app.services import auth as svc

router = APIRouter(prefix="/auth", tags=["auth"])
REFRESH_COOKIE, CSRF_COOKIE = "fs_refresh", "fs_csrf"

RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE)]
CsrfHeader = Annotated[str | None, Header(alias="X-CSRF-Token")]


def _set_cookies(response: Response, issued: svc.IssuedSession) -> TokenOut:
    s = get_settings()
    age = s.refresh_token_ttl_days * 86400
    response.set_cookie(REFRESH_COOKIE, issued.refresh_token, max_age=age, httponly=True,
                        secure=s.cookie_secure, samesite="strict", path=f"{s.api_prefix}/auth")
    # Readable by our own origin only; echoed in a header to prove the request is same-origin.
    response.set_cookie(CSRF_COOKIE, issued.csrf_token, max_age=age, httponly=False,
                        secure=s.cookie_secure, samesite="strict", path="/")
    return issued.body


@router.post("/login", response_model=TokenOut)
async def login(body: LoginIn, response: Response, db: DbSession, client: Client):
    return _set_cookies(response, await svc.login(db, body.email, body.password, client))


@router.post("/refresh", response_model=TokenOut)
async def refresh(response: Response, db: DbSession, client: Client, token: RefreshCookie = None,
                  csrf: CsrfHeader = None):
    return _set_cookies(response, await svc.rotate(db, token, csrf, client))


@router.post("/switch-org", response_model=TokenOut)
async def switch_org(body: SwitchOrgIn, response: Response, db: DbSession, client: Client,
                     token: RefreshCookie = None, csrf: CsrfHeader = None):
    return _set_cookies(response, await svc.rotate(db, token, csrf, client, switch_to=body.organization_id))


@router.post("/logout", status_code=204)
async def logout(response: Response, db: DbSession, client: Client, token: RefreshCookie = None,
                 csrf: CsrfHeader = None, authorization: Annotated[str | None, Header()] = None):
    who = None
    if authorization and authorization.lower().startswith("bearer "):
        try:
            who = await get_principal(db, client, HTTPAuthorizationCredentials(
                scheme="Bearer", credentials=authorization[7:]))
        except Unauthorized:
            who = None  # an expired access token must not prevent signing out
    await svc.logout(db, token, csrf, who, client)
    response.delete_cookie(REFRESH_COOKIE, path=f"{get_settings().api_prefix}/auth")
    response.delete_cookie(CSRF_COOKIE, path="/")


@router.get("/me", response_model=MeOut)
async def me(db: DbSession, who: CurrentUser):
    return await svc.me(db, who)


@router.patch("/me", response_model=MeOut)
async def update_profile(body: ProfileIn, db: DbSession, who: CurrentUser):
    who.user.full_name = body.full_name
    await audit.by(db, who, "user.profile_updated", "user", who.user_id)
    await db.commit()
    return await svc.me(db, who)


@router.post("/change-password", response_model=TokenOut)
async def change_password(body: ChangePasswordIn, response: Response, db: DbSession, who: CurrentUser):
    return _set_cookies(response, await svc.change_password(db, who, body.current_password, body.new_password))


@router.get("/sessions", response_model=list[SessionOut])
async def sessions(db: DbSession, who: CurrentUser, token: RefreshCookie = None):
    return await svc.sessions(db, who, token)


@router.delete("/sessions/{session_id}", status_code=204)
async def revoke_session(session_id: uuid.UUID, db: DbSession, who: CurrentUser):
    await svc.revoke_session(db, who, session_id)

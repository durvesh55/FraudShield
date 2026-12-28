from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Cookie, Header, Response
from fastapi.security import HTTPAuthorizationCredentials

from app.api.deps import Client, CurrentUser, DbSession, OwnAccount, SessionUser, get_session_principal
from app.core import rate_limit
from app.core.config import get_settings
from app.core.errors import Forbidden, Unauthorized
from app.schemas.common import Message
from app.schemas.identity import (
    AuthOptionsOut,
    ChangePasswordIn,
    ForgotPasswordIn,
    InvitationInfoOut,
    InvitationTokenIn,
    LoginIn,
    MeOut,
    MfaChallengeOut,
    MfaChangeIn,
    MfaCodeIn,
    MfaLoginIn,
    MfaSetupOut,
    NewPasswordIn,
    PasswordIn,
    ProfileIn,
    RecoveryCodesOut,
    RegisterIn,
    SessionOut,
    SwitchOrgIn,
    TokenOut,
)
from app.services import audit, invitations, recovery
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


@router.get("/options", response_model=AuthOptionsOut)
async def options():
    """What this installation offers before sign-in, so the page never shows a link that cannot work."""
    s = get_settings()
    return AuthOptionsOut(password_reset=s.mail_available, registration=s.registration_available,
                          mail_to_folder=s.mail_available and not s.smtp_host, demo=bool(s.demo_visitor_email))


@router.post("/login", response_model=TokenOut | MfaChallengeOut)
async def login(body: LoginIn, response: Response, db: DbSession, client: Client):
    out = await svc.login(db, body.email, body.password, client)
    return out if isinstance(out, MfaChallengeOut) else _set_cookies(response, out)


@router.post("/login/code", response_model=TokenOut)
async def login_code(body: MfaLoginIn, response: Response, db: DbSession, client: Client):
    return _set_cookies(response, await svc.login_with_code(db, body.challenge, body.code, client))


@router.post("/demo", response_model=TokenOut)
async def demo(response: Response, db: DbSession, client: Client, csrf: CsrfHeader = None):
    # Other websites cannot send this header, so they cannot swap someone's session for the demo one.
    if csrf is None:
        raise Forbidden("Missing CSRF header", code="csrf_failed")
    return _set_cookies(response, await svc.demo_login(db, client))


async def _limit_links(client: Client) -> None:
    await rate_limit.hit("email-link", client.ip or "unknown", get_settings().login_rate_per_minute)


@router.post("/forgot-password", response_model=Message, status_code=202)
async def forgot_password(body: ForgotPasswordIn, client: Client, later: BackgroundTasks):
    recovery.require_mail()
    await _limit_links(client)
    later.add_task(recovery.request_reset, body.email, client)
    return Message(message="If that address has an account, a link is on its way")


@router.post("/reset-password", status_code=204)
async def reset_password(body: NewPasswordIn, db: DbSession, client: Client, later: BackgroundTasks):
    await _limit_links(client)
    email = await recovery.reset_password(db, body.token, body.password, client)
    later.add_task(recovery.notify, email, "The password was reset")


@router.post("/register", response_model=Message, status_code=202)
async def register(body: RegisterIn, client: Client, later: BackgroundTasks):
    recovery.require_registration()
    await _limit_links(client)
    later.add_task(recovery.request_registration, body.organization_name, body.timezone, body.full_name, body.email)
    return Message(message="Check your email to finish")


@router.post("/register/confirm", response_model=TokenOut, status_code=201)
async def register_confirm(body: NewPasswordIn, response: Response, db: DbSession, client: Client):
    recovery.require_registration()
    await _limit_links(client)
    return _set_cookies(response, await recovery.complete_registration(db, body.token, body.password, client))


@router.post("/invitation", response_model=InvitationInfoOut)
async def invitation(body: InvitationTokenIn, db: DbSession, client: Client):
    """What the link offers. A POST, so the token stays out of server logs."""
    await _limit_links(client)
    return await invitations.describe(db, body.token)


@router.post("/invitation/accept", response_model=TokenOut, status_code=201)
async def accept_invitation(body: NewPasswordIn, response: Response, db: DbSession, client: Client):
    await _limit_links(client)
    return _set_cookies(response, await invitations.accept(db, body.token, body.password, client))


@router.post("/mfa/setup", response_model=MfaSetupOut, dependencies=[OwnAccount])
async def mfa_setup(body: PasswordIn, db: DbSession, who: SessionUser):
    return await svc.mfa_setup(db, who, body.password)


@router.post("/mfa/enable", response_model=RecoveryCodesOut, dependencies=[OwnAccount])
async def mfa_enable(body: MfaCodeIn, db: DbSession, who: SessionUser, later: BackgroundTasks):
    codes = await svc.mfa_enable(db, who, body.code)
    later.add_task(recovery.notify, who.user.email, "Two-factor sign-in was turned on")
    return RecoveryCodesOut(recovery_codes=codes)


@router.post("/mfa/disable", status_code=204, dependencies=[OwnAccount])
async def mfa_disable(body: MfaChangeIn, db: DbSession, who: CurrentUser, later: BackgroundTasks):
    await svc.mfa_disable(db, who, body.password, body.code)
    later.add_task(recovery.notify, who.user.email, "Two-factor sign-in was turned off")


@router.post("/mfa/recovery-codes", response_model=RecoveryCodesOut, dependencies=[OwnAccount])
async def mfa_recovery_codes(body: MfaChangeIn, db: DbSession, who: CurrentUser):
    return RecoveryCodesOut(recovery_codes=await svc.new_recovery_codes(db, who, body.password, body.code))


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
            who = await get_session_principal(db, client, HTTPAuthorizationCredentials(
                scheme="Bearer", credentials=authorization[7:]))
        except Unauthorized:
            who = None  # an expired access token must not prevent signing out
    await svc.logout(db, token, csrf, who, client)
    response.delete_cookie(REFRESH_COOKIE, path=f"{get_settings().api_prefix}/auth")
    response.delete_cookie(CSRF_COOKIE, path="/")


@router.get("/me", response_model=MeOut)
async def me(db: DbSession, who: SessionUser):
    return await svc.me(db, who)


@router.patch("/me", response_model=MeOut, dependencies=[OwnAccount])
async def update_profile(body: ProfileIn, db: DbSession, who: CurrentUser):
    who.user.full_name = body.full_name
    await audit.by(db, who, "user.profile_updated", "user", who.user_id)
    await db.commit()
    return await svc.me(db, who)


@router.post("/change-password", response_model=TokenOut, dependencies=[OwnAccount])
async def change_password(body: ChangePasswordIn, response: Response, db: DbSession, who: CurrentUser):
    return _set_cookies(response, await svc.change_password(db, who, body.current_password, body.new_password))


@router.get("/sessions", response_model=list[SessionOut], dependencies=[OwnAccount])
async def sessions(db: DbSession, who: CurrentUser, token: RefreshCookie = None):
    return await svc.sessions(db, who, token)


@router.delete("/sessions/{session_id}", status_code=204, dependencies=[OwnAccount])
async def revoke_session(session_id: uuid.UUID, db: DbSession, who: CurrentUser):
    await svc.revoke_session(db, who, session_id)

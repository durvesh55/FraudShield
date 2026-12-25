import asyncio
import time

import jwt
import pytest
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import tenant_session
from tests.conftest import PASSWORD, Api


async def login(http, tenant, role="soc_analyst", password=PASSWORD):
    return await http.post("/api/v1/auth/login", json={"email": tenant.email(role), "password": password})


async def refresh(http, csrf=None):
    return await http.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf or http.cookies.get("fs_csrf", "")})


async def test_login_returns_profile_and_safe_cookies(http, acme):
    r = await login(http, acme)
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["role"] == "soc_analyst"
    assert "alerts:write" in body["user"]["permissions"]
    cookie = next(c for c in r.headers.get_list("set-cookie") if c.startswith("fs_refresh"))
    assert "HttpOnly" in cookie and "samesite=strict" in cookie.lower() and "Path=/api/v1/auth" in cookie
    assert "refresh" not in r.text.lower()  # the refresh token never appears in the body


async def test_login_failure_does_not_reveal_whether_the_email_exists(http, acme):
    wrong = await login(http, acme, password="Wrong-Password-1")
    unknown = await http.post("/api/v1/auth/login", json={"email": "ghost@acme.example", "password": "Wrong-Password-1"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]


async def test_lockout_after_repeated_failures(http, acme):
    for _ in range(get_settings().login_failures_before_lockout):
        assert (await login(http, acme, password="nope")).status_code == 401
    r = await login(http, acme)  # the right password no longer helps
    assert r.status_code == 429 and r.json()["error"]["code"] == "account_locked"
    assert int(r.headers["retry-after"]) > 0


async def test_refresh_rotates_the_token(http, acme):
    await login(http, acme)
    before = http.cookies["fs_refresh"]
    r = await refresh(http)
    assert r.status_code == 200 and http.cookies["fs_refresh"] != before


async def test_refresh_requires_the_csrf_header(http, acme):
    await login(http, acme)
    r = await http.post("/api/v1/auth/refresh")
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_failed"
    assert (await refresh(http, "wrong")).status_code == 403


async def _age_tokens(acme):
    async with tenant_session(acme.org_id) as db:
        await db.execute(text("UPDATE refresh_tokens SET revoked_at = revoked_at - interval '1 minute'"))
        await db.commit()


async def test_reusing_an_old_refresh_token_revokes_the_whole_session(http, acme, sign_in):
    await login(http, acme)
    stolen, csrf = http.cookies["fs_refresh"], http.cookies["fs_csrf"]
    await refresh(http)
    current, current_csrf = http.cookies["fs_refresh"], http.cookies["fs_csrf"]
    await _age_tokens(acme)

    http.cookies.clear()
    r = await http.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf, "Cookie": f"fs_refresh={stolen}"})
    assert r.status_code == 401
    r = await http.post("/api/v1/auth/refresh",
                        headers={"X-CSRF-Token": current_csrf, "Cookie": f"fs_refresh={current}"})
    assert r.status_code == 401, "the legitimate token must be revoked too"
    admin = await sign_in(acme, "org_admin")
    logs = await admin.ok("GET", "/audit-logs", params={"q": "reuse"})
    assert logs["total"] == 1


async def test_concurrent_refresh_does_not_sign_the_user_out(http, acme):
    await login(http, acme)
    old, csrf = http.cookies["fs_refresh"], http.cookies["fs_csrf"]
    assert (await refresh(http)).status_code == 200
    new, new_csrf = http.cookies["fs_refresh"], http.cookies["fs_csrf"]
    http.cookies.clear()
    r = await http.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf, "Cookie": f"fs_refresh={old}"})
    assert r.json()["error"]["code"] == "refresh_superseded"
    r = await http.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": new_csrf, "Cookie": f"fs_refresh={new}"})
    assert r.status_code == 200


async def test_logout_ends_access_and_refresh(http, acme):
    api = Api(http, (await login(http, acme)).json()["access_token"])
    token, csrf = http.cookies["fs_refresh"], http.cookies["fs_csrf"]
    assert (await api("POST", "/auth/logout", headers={"X-CSRF-Token": csrf})).status_code == 204
    assert (await api("GET", "/auth/me")).status_code == 401
    r = await http.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf, "Cookie": f"fs_refresh={token}"})
    assert r.status_code == 401


async def test_password_change_invalidates_other_sessions(http, acme):
    api = Api(http, (await login(http, acme)).json()["access_token"])
    await asyncio.sleep(1.1)  # `iat` has one-second resolution
    bad = await api("POST", "/auth/change-password", json={"current_password": "x", "new_password": "Another-Horse-43"})
    assert bad.status_code == 400
    r = await api("POST", "/auth/change-password", json={"current_password": PASSWORD, "new_password": "Another-Horse-43"})
    assert r.status_code == 200
    assert (await api("GET", "/auth/me")).status_code == 401
    assert (await Api(http, r.json()["access_token"])("GET", "/auth/me")).status_code == 200
    assert (await login(http, acme)).status_code == 401


async def test_sessions_can_be_listed_and_revoked(http, acme):
    await login(http, acme)
    http.cookies.clear()
    api = Api(http, (await login(http, acme)).json()["access_token"])
    rows = await api.ok("GET", "/auth/sessions")
    assert len(rows) == 2 and sum(s["current"] for s in rows) == 1
    other = next(s for s in rows if not s["current"])
    assert (await api("DELETE", f"/auth/sessions/{other['id']}")).status_code == 204
    assert len(await api.ok("GET", "/auth/sessions")) == 1


def _forge(acme, secret=None, algorithm="HS256", **claims):
    s, now = get_settings(), int(time.time())
    payload = {"sub": str(acme.users["org_admin"]), "org": str(acme.org_id), "role": "org_admin",
               "iss": s.jwt_issuer, "aud": s.jwt_audience, "iat": now, "exp": now + 600, "sid": "s", "jti": "x", "typ": "access"}
    return jwt.encode(payload | claims, secret if secret is not None else s.jwt_secret, algorithm=algorithm)


@pytest.mark.parametrize("kw", [{"secret": "other-secret-other-secret-other-secret"}, {"exp": 1},
                                {"aud": "someone-else"}, {"iss": "evil"}, {"typ": "refresh"},
                                {"algorithm": "none", "secret": ""}])
async def test_forged_or_expired_tokens_are_rejected(http, acme, kw):
    assert (await Api(http, _forge(acme))("GET", "/auth/me")).status_code == 200  # the helper itself is valid
    assert (await Api(http, _forge(acme, **kw))("GET", "/auth/me")).status_code == 401

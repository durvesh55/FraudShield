"""The shared demo sign-in: open to everyone, so it must be harmless."""

from __future__ import annotations

import pytest
from pydantic import ValidationError
from sqlalchemy import text

from app.core.config import Settings, get_settings
from tests.conftest import PASSWORD, Api

HEADER = {"X-CSRF-Token": ""}


@pytest.fixture
async def demo(acme, owner, monkeypatch):
    async with owner() as db:
        await db.execute(text("SELECT set_config('app.current_org_id', :o, true)"), {"o": str(acme.org_id)})
        await db.execute(text("UPDATE organizations SET is_demo = true WHERE id = :o"), {"o": acme.org_id})
        await db.commit()
    monkeypatch.setattr(get_settings(), "demo_visitor_email", acme.email("viewer"))
    return acme


async def enter(http) -> Api:
    r = await http.post("/api/v1/auth/demo", headers=HEADER)
    assert r.status_code == 200, r.text
    assert r.json()["user"]["is_demo_visitor"] is True
    return Api(http, r.json()["access_token"])


async def test_off_unless_configured(http, acme):
    assert (await http.get("/api/v1/auth/options")).json()["demo"] is False
    assert (await http.post("/api/v1/auth/demo", headers=HEADER)).status_code == 404


async def test_a_visitor_can_look_around(http, demo):
    assert (await http.get("/api/v1/auth/options")).json()["demo"] is True
    api = await enter(http)
    for path in ("/fraud/dashboard", "/fraud/network", "/transactions", "/alerts", "/incidents", "/auth/me"):
        await api.ok("GET", path)


async def test_a_visitor_cannot_change_anything_or_see_other_visitors(http, demo):
    api = await enter(http)
    for method, path, body in (
        ("PATCH", "/auth/me", {"full_name": "Someone Else"}),
        ("POST", "/auth/change-password", {"current_password": PASSWORD, "new_password": "Another-Passw0rd-9"}),
        ("POST", "/auth/mfa/setup", {"password": PASSWORD}),
        ("GET", "/auth/sessions", None),
        ("DELETE", f"/auth/sessions/{demo.org_id}", None),
    ):
        r = await api(method, path, json=body)
        assert (r.status_code, r.json()["error"]["code"]) == (403, "demo_account"), f"{method} {path}: {r.text}"
    for path in ("/audit-logs", "/users", "/evidence"):
        assert (await api("GET", path)).status_code == 403, path


async def test_other_people_keep_their_account_settings(demo, sign_in):
    api = await sign_in(demo, "soc_analyst")
    assert (await api.ok("GET", "/auth/me"))["is_demo_visitor"] is False
    await api.ok("GET", "/auth/sessions")


async def test_other_websites_cannot_start_it(http, demo):
    assert (await http.post("/api/v1/auth/demo")).status_code == 403


async def test_a_wrong_setting_opens_nothing(http, demo, monkeypatch):
    for email in (demo.email("org_admin"), demo.email("auditor"), "nobody@acme.example"):
        monkeypatch.setattr(get_settings(), "demo_visitor_email", email)
        assert (await http.post("/api/v1/auth/demo", headers=HEADER)).status_code == 503, email


async def test_a_real_organization_is_never_opened(http, acme, monkeypatch):
    monkeypatch.setattr(get_settings(), "demo_visitor_email", acme.email("viewer"))
    assert (await http.post("/api/v1/auth/demo", headers=HEADER)).status_code == 503


async def test_attempts_are_limited(http, demo, monkeypatch):
    monkeypatch.setattr(get_settings(), "login_rate_per_minute", 2)
    codes = [(await http.post("/api/v1/auth/demo", headers=HEADER)).status_code for _ in range(6)]
    assert 429 in codes


async def test_letter_case_in_the_setting_does_not_unlock_the_account(http, demo, monkeypatch):
    monkeypatch.setattr(get_settings(), "demo_visitor_email", " " + demo.email("viewer").upper())
    api = await enter(http)
    assert (await api("GET", "/auth/sessions")).status_code == 403


async def refresh(http):
    return await http.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": http.cookies.get("fs_csrf")})


async def test_a_refreshed_visitor_is_still_a_visitor(http, demo):
    await enter(http)
    r = await refresh(http)
    assert r.status_code == 200, r.text
    api = Api(http, r.json()["access_token"])
    await api.ok("GET", "/alerts")
    assert (await api("GET", "/auth/sessions")).status_code == 403


async def close(demo, owner, monkeypatch):
    monkeypatch.setattr(get_settings(), "demo_visitor_email", None)


async def promote(demo, owner, monkeypatch):
    async with owner() as db:
        await db.execute(text("SELECT set_config('app.current_org_id', :o, true)"), {"o": str(demo.org_id)})
        done = await db.execute(text("UPDATE user_roles SET role_id = (SELECT id FROM roles WHERE code = 'org_admin') "
                                     "WHERE user_id = :u"), {"u": demo.users["viewer"]})
        assert done.rowcount == 1
        await db.commit()


@pytest.mark.parametrize("change", [close, promote])
async def test_open_sessions_end_when_the_account_is_no_longer_a_demo(http, demo, owner, monkeypatch, change):
    api = await enter(http)
    await api.ok("GET", "/alerts")
    await change(demo, owner, monkeypatch)
    assert (await api("GET", "/alerts")).status_code == 401
    assert (await refresh(http)).status_code == 401


def test_production_refuses_the_setting():
    with pytest.raises(ValidationError, match="FS_DEMO_VISITOR_EMAIL"):
        Settings(_env_file=None, env="production", jwt_secret="a" * 40, encryption_key="b" * 40, cookie_secure=True,
                 redis_url="redis://redis:6379/0", demo_visitor_email="viewer@meridian.example")

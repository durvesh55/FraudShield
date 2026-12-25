"""Forgotten passwords, organization registration and two-factor sign-in."""

import re

import pytest
from sqlalchemy import text

from app.core import mfa
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.main import app
from app.services import organizations
from scripts import manage
from tests.conftest import PASSWORD, Api, wait_for

NEW = "Another-Horse-43"


def inbox() -> list[str]:
    folder = get_settings().data_dir / "outbox"
    return [p.read_text(encoding="utf-8") for p in sorted(folder.glob("*.txt"))] if folder.exists() else []


def link_token(message: str) -> str:
    return re.search(r"https?://\S+#(\S+)", message)[1]


async def login(http, email, password=PASSWORD):
    return await http.post("/api/v1/auth/login", json={"email": email, "password": password})


async def turn_on(api, monkeypatch, step=1_000_000):
    monkeypatch.setattr(mfa, "current_step", lambda: step)
    secret = (await api.ok("POST", "/auth/mfa/setup", json={"password": PASSWORD}))["secret"]
    codes = (await api.ok("POST", "/auth/mfa/enable", json={"code": mfa.code_at(secret, step)}))["recovery_codes"]
    monkeypatch.setattr(mfa, "current_step", lambda: step + 5)
    return secret, codes, step + 5


# -- forgotten password ------------------------------------------------------------------------
async def test_a_reset_link_works_once_and_ends_every_session(http, anon, sign_in, acme):
    old = await sign_in(acme, "viewer")
    email = acme.email("viewer")
    await anon.ok("POST", "/auth/forgot-password", json={"email": email})
    token = link_token(inbox()[0])
    assert (await anon("POST", "/auth/reset-password", json={"token": token, "password": "short"})).status_code == 422
    await anon.ok("POST", "/auth/reset-password", json={"token": token, "password": NEW})
    assert (await old("GET", "/auth/me")).status_code == 401
    assert (await login(http, email)).status_code == 401
    assert (await login(http, email, NEW)).status_code == 200
    again = await anon("POST", "/auth/reset-password", json={"token": token, "password": PASSWORD})
    assert again.status_code == 400 and again.json()["error"]["code"] == "link_expired"
    assert "The password was reset" in inbox()[-1]
    admin = await sign_in(acme, "org_admin")
    actions = {r["action"] for r in (await admin.ok("GET", "/audit-logs"))["items"]}
    assert {"auth.password_reset_requested", "auth.password_reset"} <= actions
    assert (await admin.ok("GET", "/audit-logs/verify-chain"))["valid"] is True


async def test_asking_for_a_reset_does_not_reveal_who_has_an_account(anon, acme):
    known = await anon("POST", "/auth/forgot-password", json={"email": acme.email("viewer")})
    unknown = await anon("POST", "/auth/forgot-password", json={"email": "ghost@acme.example"})
    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())
    assert len(inbox()) == 1


async def test_a_newer_link_replaces_the_older_and_an_address_is_not_flooded(anon, acme):
    for _ in range(5):
        r = await anon("POST", "/auth/forgot-password", json={"email": acme.email("viewer")})
        assert r.status_code == 202
    sent = inbox()
    assert len(sent) == 3
    tokens = [link_token(m) for m in sent]
    results = [(await anon("POST", "/auth/reset-password", json={"token": t, "password": NEW})).status_code
               for t in tokens]
    assert sorted(results) == [204, 400, 400]


async def test_a_disabled_member_gets_no_reset_link(anon, sign_in, acme):
    admin = await sign_in(acme, "org_admin")
    await admin.ok("PATCH", f"/users/{acme.users['viewer']}", json={"is_active": False})
    await anon.ok("POST", "/auth/forgot-password", json={"email": acme.email("viewer")})
    assert inbox() == []


async def test_a_reset_lifts_the_lockout_an_attacker_caused(http, anon, acme):
    email = acme.email("viewer")
    for _ in range(6):
        await login(http, email, "Wrong-Password-1")
    assert (await login(http, email)).status_code == 429
    await anon.ok("POST", "/auth/forgot-password", json={"email": email})
    await anon.ok("POST", "/auth/reset-password", json={"token": link_token(inbox()[0]), "password": NEW})
    assert (await login(http, email, NEW)).status_code == 200


async def test_links_use_the_configured_address_not_the_host_header(anon, acme):
    await anon.ok("POST", "/auth/forgot-password", json={"email": acme.email("viewer")},
                  headers={"Host": "evil.example", "X-Forwarded-Host": "evil.example"})
    assert "evil.example" not in inbox()[0] and get_settings().public_url in inbox()[0]


# -- two-factor sign-in ------------------------------------------------------------------------
def test_codes_match_the_published_rfc_6238_vectors():
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # noqa: S105 - from the RFC
    for at, code in ((59, "287082"), (1111111109, "081804"), (1234567890, "005924"), (20000000000, "353130")):
        assert mfa.code_at(secret, at // 30) == code


async def test_with_two_factor_on_a_password_alone_gives_no_session(http, sign_in, acme, monkeypatch):
    api = await sign_in(acme, "viewer")
    secret, _, step = await turn_on(api, monkeypatch)
    http.cookies.clear()
    first = await login(http, acme.email("viewer"))
    assert first.status_code == 200 and set(first.json()) == {"mfa_required", "challenge"}
    assert not first.headers.get_list("set-cookie")
    body = {"challenge": first.json()["challenge"], "code": mfa.code_at(secret, step)}
    done = await http.post("/api/v1/auth/login/code", json=body)
    assert done.status_code == 200 and done.json()["user"]["mfa_enabled"] is True
    # Neither the challenge nor the code can be used again.
    assert (await http.post("/api/v1/auth/login/code", json=body)).json()["error"]["code"] == "challenge_expired"
    second = (await login(http, acme.email("viewer"))).json()["challenge"]
    replay = await http.post("/api/v1/auth/login/code", json=body | {"challenge": second})
    assert replay.status_code == 401 and replay.json()["error"]["code"] == "invalid_code"


async def test_a_recovery_code_works_once(http, sign_in, acme, monkeypatch):
    _, codes, _ = await turn_on(await sign_in(acme, "viewer"), monkeypatch)
    for expected in (200, 401):
        challenge = (await login(http, acme.email("viewer"))).json()["challenge"]
        r = await http.post("/api/v1/auth/login/code", json={"challenge": challenge, "code": codes[0].lower()})
        assert r.status_code == expected
        if expected == 200:
            assert r.json()["user"]["recovery_codes_left"] == 9


async def test_guessing_codes_is_locked_even_with_fresh_challenges(http, sign_in, acme, monkeypatch):
    secret, _, step = await turn_on(await sign_in(acme, "viewer"), monkeypatch)
    for expected in (401, 401, 401, 401, 401, 429):
        challenge = (await login(http, acme.email("viewer"))).json()["challenge"]
        r = await http.post("/api/v1/auth/login/code", json={"challenge": challenge, "code": "ABCDEF"})
        assert r.status_code == expected
    r = await http.post("/api/v1/auth/login/code", json={"challenge": challenge, "code": mfa.code_at(secret, step)})
    assert r.status_code == 429


async def test_a_stolen_session_cannot_turn_two_factor_on_or_off(sign_in, acme, monkeypatch):
    api = await sign_in(acme, "viewer")
    assert (await api("POST", "/auth/mfa/setup", json={"password": "Wrong-Password-1"})).status_code == 400
    secret, _, step = await turn_on(api, monkeypatch)
    code = mfa.code_at(secret, step)
    for body in ({"password": "Wrong-Password-1", "code": code}, {"password": PASSWORD, "code": "ABCDEF"}):
        assert (await api("POST", "/auth/mfa/disable", json=body)).status_code == 400
    assert (await api("POST", "/auth/mfa/disable", json={"password": PASSWORD, "code": code})).status_code == 204
    assert (await api.ok("GET", "/auth/me"))["mfa_enabled"] is False


async def test_a_password_reset_does_not_remove_two_factor(http, anon, sign_in, acme, monkeypatch):
    await turn_on(await sign_in(acme, "viewer"), monkeypatch)
    stale = (await login(http, acme.email("viewer"))).json()["challenge"]
    await anon.ok("POST", "/auth/forgot-password", json={"email": acme.email("viewer")})
    message = next(m for m in inbox() if "/reset-password#" in m)
    await anon.ok("POST", "/auth/reset-password", json={"token": link_token(message), "password": NEW})
    assert (await login(http, acme.email("viewer"), NEW)).json()["mfa_required"] is True
    r = await http.post("/api/v1/auth/login/code", json={"challenge": stale, "code": "123456"})
    assert r.json()["error"]["code"] == "challenge_expired"


async def test_the_database_holds_no_readable_secret_or_code(owner, sign_in, acme, monkeypatch):
    secret, codes, _ = await turn_on(await sign_in(acme, "viewer"), monkeypatch)
    async with owner() as db:
        row = str((await db.execute(text("SELECT mfa_secret, mfa_recovery_hashes FROM users WHERE id = :u"),
                                    {"u": acme.users["viewer"]})).one())
        stored = await db.scalar(text("SELECT mfa_secret FROM users WHERE id = :u"), {"u": acme.users["viewer"]})
    assert secret not in row and not any(mfa.normalise(c) in row or c in row for c in codes)
    with pytest.raises(RuntimeError):  # a stored secret is useless on another account
        mfa.decrypt(stored, acme.users["org_admin"])


async def test_the_operator_can_reset_two_factor(owner, http, sign_in, acme, monkeypatch):
    api = await sign_in(acme, "viewer")
    await turn_on(api, monkeypatch)
    async with owner() as db:
        await manage.reset_mfa(db, email=acme.email("viewer"))
    assert (await api("GET", "/auth/me")).status_code == 401
    assert "access_token" in (await login(http, acme.email("viewer"))).json()


async def test_an_organization_can_require_two_factor(http, sign_in, acme, monkeypatch):
    admin, viewer = await sign_in(acme, "org_admin"), await sign_in(acme, "viewer")
    rule = {"require_mfa": True}
    assert (await admin("PATCH", "/organizations/current", json=rule)).json()["error"]["code"] == "mfa_off"
    secret, _, step = await turn_on(admin, monkeypatch)
    assert (await admin.ok("PATCH", "/organizations/current", json=rule))["settings"]["require_mfa"] is True
    have = {m["role"]: m["mfa_enabled"] for m in await admin.ok("GET", "/users")}
    assert have["org_admin"] is True and have["viewer"] is False
    # It applies at once to a session that already existed, on every route except those needed to comply.
    allowed = {("get", "/auth/me"), ("post", "/auth/mfa/setup"), ("post", "/auth/mfa/enable"), ("post", "/auth/logout")}
    public = {"/auth/options", "/health/live", "/health/ready"}
    checked = 0
    for path, ops in app.openapi()["paths"].items():
        short = path.removeprefix(get_settings().api_prefix)
        for method, op in ops.items():
            if short in public or (method, short) in allowed or not op.get("security"):
                continue
            url = re.sub(r"{\w+}", "00000000-0000-0000-0000-000000000000", short)
            r = await viewer(method.upper(), url)
            assert r.status_code == 403 and r.json()["error"]["code"] == "mfa_setup_required", f"{method} {short}"
            checked += 1
    assert checked > 50
    assert (await viewer.ok("GET", "/auth/me"))["organization"]["settings"]["require_mfa"] is True
    await turn_on(viewer, monkeypatch, step=2_000_000)
    assert (await viewer("GET", "/alerts")).status_code == 200
    # Nobody can turn it off again while the rule stands.
    monkeypatch.setattr(mfa, "current_step", lambda: step)
    body = {"password": PASSWORD, "code": mfa.code_at(secret, step)}
    assert (await admin("POST", "/auth/mfa/disable", json=body)).json()["error"]["code"] == "mfa_required_by_org"
    await admin.ok("PATCH", "/organizations/current", json={"require_mfa": False})
    assert (await admin("POST", "/auth/mfa/disable", json=body)).status_code == 204


async def test_the_two_factor_rule_does_not_reach_other_organizations(sign_in, acme, rival, monkeypatch):
    admin = await sign_in(acme, "org_admin")
    await turn_on(admin, monkeypatch)
    await admin.ok("PATCH", "/organizations/current", json={"require_mfa": True})
    assert (await (await sign_in(rival, "viewer"))("GET", "/alerts")).status_code == 200


# -- registering an organization ---------------------------------------------------------------
REGISTER = {"organization_name": "Fresh Bank", "full_name": "First Person", "email": "first@fresh.example",
            "timezone": "Asia/Kolkata"}


async def test_registering_creates_an_isolated_organization_that_can_run_the_simulator(http, anon, acme):
    await anon.ok("POST", "/auth/register", json=REGISTER)
    message = inbox()[0]
    assert "Fresh Bank" not in message and "First Person" not in message  # nothing typed is repeated
    assert (await login(http, REGISTER["email"])).status_code == 401  # nothing exists before confirmation
    token = link_token(message)
    r = await http.post("/api/v1/auth/register/confirm", json={"token": token, "password": PASSWORD})
    assert r.status_code == 201 and r.json()["user"]["role"] == "org_admin"
    assert r.json()["user"]["organization"]["is_demo"] is False
    api = Api(http, r.json()["access_token"])
    assert (await api.ok("GET", "/transactions/accounts"))["total"] == 0
    assert (await api("GET", f"/transactions/accounts/{acme.account_id}/history")).status_code == 404
    assert len(await api.ok("GET", "/detection-rules")) == 10
    assert (await api.ok("POST", "/organizations/accounts/samples"))["added"] == 4
    assert (await api("POST", "/organizations/accounts/samples")).status_code == 409
    account = (await api.ok("GET", "/transactions/accounts"))["items"][0]["id"]
    run = await api.ok("POST", "/simulator/runs", json={"scenario": "account_takeover", "account_id": account,
                                                        "events_per_minute": 600, "seed": 7})

    async def finished():
        return (await api.ok("GET", f"/simulator/runs/{run['id']}"))["run"]["status"] == "completed"

    await wait_for(finished)
    assert (await api.ok("GET", "/alerts"))["total"] >= 1
    csv = "account_ref,holder_name,last4\nFB-1,A Holder,1234\n"
    assert await api.ok("POST", "/organizations/accounts/import", json={"csv": csv}) == {"added": 1, "already_present": 0}
    assert await api.ok("POST", "/organizations/accounts/import", json={"csv": csv}) == {"added": 0, "already_present": 1}
    assert (await api("POST", "/organizations/accounts/import", json={"csv": csv + "x,,1"})).status_code == 422
    assert (await api.ok("GET", "/audit-logs/verify-chain"))["valid"] is True
    again = await http.post("/api/v1/auth/register/confirm", json={"token": token, "password": PASSWORD})
    assert again.status_code == 400


async def test_registering_a_known_address_looks_the_same_and_creates_nothing(anon, acme):
    new = await anon("POST", "/auth/register", json=REGISTER)
    known = await anon("POST", "/auth/register", json=REGISTER | {"email": acme.email("viewer")})
    assert (new.status_code, new.json()) == (known.status_code, known.json())
    assert "already has an account" in inbox()[-1] and "#" not in inbox()[-1]


async def test_only_admins_add_accounts(sign_in, acme):
    manager = await sign_in(acme, "security_manager")
    assert (await manager("POST", "/organizations/accounts/samples")).status_code == 403
    assert (await manager("POST", "/organizations/accounts/import", json={"csv": "x"})).status_code == 403


async def test_registration_can_be_closed(anon, monkeypatch):
    monkeypatch.setattr(get_settings(), "allow_registration", False)
    assert (await anon("POST", "/auth/register", json=REGISTER)).status_code == 404
    assert (await anon.ok("GET", "/auth/options"))["registration"] is False


def test_production_without_mail_offers_neither():
    s = Settings(_env_file=None, env="production", jwt_secret="x" * 40, encryption_key="y" * 40,
                 redis_url="redis://r:6379/0", cookie_secure=True)
    assert not s.mail_available and not s.registration_available


# -- inviting people ---------------------------------------------------------------------------
INVITE = {"email": "New@acme.example", "full_name": "New Person", "role": "viewer"}


async def test_an_invited_person_chooses_their_own_password_and_the_link_works_once(http, anon, sign_in, acme):
    admin = await sign_in(acme, "org_admin")
    await admin.ok("POST", "/users/invitations", json=INVITE)
    assert len(await admin.ok("GET", "/users")) == len(acme.users)  # no account exists yet
    assert [i["email"] for i in await admin.ok("GET", "/users/invitations")] == [INVITE["email"]]
    message = inbox()[0]
    assert acme.email("org_admin") in message and "New Person" not in message
    token = link_token(message)
    info = await anon.ok("POST", "/auth/invitation", json={"token": token})
    assert info["role_name"] == "Viewer" and info["email"] == INVITE["email"]
    r = await http.post("/api/v1/auth/invitation/accept", json={"token": token, "password": NEW})
    assert r.status_code == 201 and r.json()["user"]["role"] == "viewer"
    assert r.json()["user"]["organization"]["id"] == str(acme.org_id)
    assert (await login(http, "new@acme.example", NEW)).status_code == 200
    assert await admin.ok("GET", "/users/invitations") == []
    assert (await anon("POST", "/auth/invitation/accept", json={"token": token, "password": NEW})).status_code == 400
    assert (await admin("POST", "/users/invitations", json=INVITE)).status_code == 409  # now a member
    actions = {r["action"] for r in (await admin.ok("GET", "/audit-logs"))["items"]}
    assert {"user.invited", "user.created"} <= actions
    assert (await admin.ok("GET", "/audit-logs/verify-chain"))["valid"] is True


async def test_inviting_does_not_reveal_or_touch_an_account_elsewhere(sign_in, acme, rival):
    admin = await sign_in(acme, "org_admin")
    seen = []
    for email in (rival.email("viewer"), "ghost@nowhere.example"):
        r = await admin("POST", "/users/invitations", json=INVITE | {"email": email})
        seen.append((r.status_code, sorted(r.json())))
    assert seen[0] == seen[1] and seen[0][0] == 202
    assert len(await admin.ok("GET", "/users/invitations")) == 2  # listed alike too
    to_member = next(m for m in inbox() if m.startswith(f"To: {rival.email('viewer')}"))
    assert "#" not in to_member and "already has" in to_member
    other = await sign_in(rival, "org_admin")
    assert await other.ok("GET", "/users/invitations") == []


async def test_accounts_cannot_be_created_for_others(sign_in, acme):
    admin = await sign_in(acme, "org_admin")
    assert (await admin("POST", "/users", json=INVITE | {"password": PASSWORD})).status_code == 405


async def test_a_cancelled_invitation_is_refused(anon, sign_in, acme):
    admin = await sign_in(acme, "org_admin")
    await admin.ok("POST", "/users/invitations", json=INVITE)
    await admin.ok("POST", "/users/invitations/cancel", json={"email": INVITE["email"]})
    assert (await admin("POST", "/users/invitations/cancel", json={"email": INVITE["email"]})).status_code == 404
    body = {"token": link_token(inbox()[0]), "password": NEW}
    assert (await anon("POST", "/auth/invitation/accept", json=body)).json()["error"]["code"] == "link_expired"


async def test_an_invitation_dies_with_the_inviters_rights(owner, anon, sign_in, acme):
    admin = await sign_in(acme, "org_admin")
    await admin.ok("POST", "/users/invitations", json=INVITE)
    async with owner() as db:
        db.info["org_id"] = acme.org_id
        await db.execute(text("UPDATE user_roles SET is_active = false WHERE user_id = :u"),
                         {"u": acme.users["org_admin"]})
        await db.commit()
    body = {"token": link_token(inbox()[0]), "password": NEW}
    assert (await anon("POST", "/auth/invitation/accept", json=body)).status_code == 400


async def test_invitations_are_limited_per_address_and_per_organization(sign_in, acme):
    admin = await sign_in(acme, "org_admin")
    codes = [(await admin("POST", "/users/invitations", json=INVITE)).status_code for _ in range(31)]
    assert codes == [202] * 30 + [429]
    assert len(inbox()) == 3


async def test_the_operator_can_add_a_person_without_email(owner, http, acme):
    async with owner() as db:
        await manage.add_user(db, slug="acme", admin_email=acme.email("org_admin"), email="op@acme.example",
                              full_name="Added Person", role="viewer", password=NEW)
    r = await login(http, "op@acme.example", NEW)
    assert r.status_code == 200 and r.json()["user"]["organization"]["id"] == str(acme.org_id)


def test_import_limits_hold_while_the_file_is_read(monkeypatch):
    built = 0

    class Counting(organizations.csv.DictReader):
        def __next__(self):
            nonlocal built
            built += 1
            return super().__next__()

    monkeypatch.setattr(organizations.csv, "DictReader", Counting)
    with pytest.raises(AppError, match="columns"):
        organizations.parse_accounts("a," * 100_000 + "a\n" + "x\n" * 100_000)
    assert built == 0
    with pytest.raises(AppError, match="at most"):
        organizations.parse_accounts("account_ref\n" + "x\n" * 200_000)
    assert built == organizations.MAX_IMPORT + 1

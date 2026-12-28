"""Cross-tenant isolation, IDOR, privilege escalation and unauthenticated access."""

import asyncio
import uuid

import pytest
from sqlalchemy import text

from app.api.v1 import health
from app.core.config import get_settings
from app.core.permissions import permissions_for
from app.db.base import TENANT_TABLES
from app.db.session import get_db, session_factory, tenant_session
from app.main import app
from tests.conftest import ROLES
from tests.integration.test_cases import raise_alert, upload
from tests.integration.test_ingestion import txn


async def _policies():
    async with tenant_session(None) as db:
        return (await db.execute(text(
            "SELECT relname, relrowsecurity AND relforcerowsecurity FROM pg_class "
            "WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace"))).all()


async def test_every_table_with_an_organization_has_forced_rls():
    protected = {name for name, forced in await _policies() if forced}
    async with tenant_session(None) as db:
        owned = set(await db.scalars(text("SELECT table_name FROM information_schema.columns WHERE "
                                          "column_name = 'organization_id' AND table_schema = 'public'")))
    # refresh_tokens is looked up by an unguessable token hash before any tenant is known.
    assert owned - {"refresh_tokens"} <= protected
    assert "organizations" in protected


async def test_runtime_role_has_no_way_around_rls():
    async with tenant_session(None) as db:
        row = (await db.execute(text("SELECT rolsuper, rolbypassrls, rolcreaterole, rolcreatedb FROM pg_roles "
                                     "WHERE rolname = current_user"))).one()
        assert not any(row)
        owned = await db.scalar(text("SELECT count(*) FROM pg_tables WHERE schemaname = 'public' "
                                     "AND tableowner = current_user"))
        assert owned == 0


@pytest.mark.parametrize("table", TENANT_TABLES)
async def test_raw_sql_sees_only_the_current_tenant(sign_in, acme, rival, table):
    if table in ("transactions", "risk_assessments", "alerts"):
        await raise_alert(await sign_in(acme), acme)
    async with tenant_session(rival.org_id) as db:
        leaked = await db.scalar(text(f"SELECT count(*) FROM {table} WHERE organization_id = :o"), {"o": acme.org_id})
        assert leaked == 0
    async with tenant_session(None) as db:
        assert await db.scalar(text(f"SELECT count(*) FROM {table}")) == 0


async def test_rows_cannot_be_written_into_another_tenant(acme, rival):
    async with tenant_session(rival.org_id) as db:
        with pytest.raises(Exception, match="row-level security"):
            await db.execute(text("INSERT INTO incidents (id, organization_id, title, description, priority, status,"
                                  " updated_at) VALUES (:i, :o, 'x', '', 'low', 'open', now())"),
                             {"i": uuid.uuid4(), "o": acme.org_id})
    async with tenant_session(rival.org_id) as db:
        n = await db.execute(text("UPDATE bank_accounts SET holder_name = 'pwned' WHERE id = :i"), {"i": acme.account_id})
        assert n.rowcount == 0


async def test_tenant_context_never_leaks_between_pooled_connections(acme, rival):
    async def names(org):
        async with tenant_session(org) as db:
            first = list(await db.scalars(text("SELECT holder_name FROM bank_accounts")))
            await db.commit()  # context must survive a commit on the same session
            await asyncio.sleep(0)
            return first + list(await db.scalars(text("SELECT holder_name FROM bank_accounts")))

    results = await asyncio.gather(*[names(acme.org_id if i % 2 else rival.org_id) for i in range(60)])
    for i, got in enumerate(results):
        assert got == [f"Holder {'acme' if i % 2 else 'rival'}"] * 2
    async with session_factory()() as db:
        assert list(await db.scalars(text("SELECT holder_name FROM bank_accounts"))) == []


async def test_idor_every_object_of_another_tenant_is_404(sign_in, acme, rival):
    a = await sign_in(acme)
    alert = await raise_alert(a, acme)
    t = (await a.ok("GET", "/transactions"))["items"][0]["id"]
    inc = (await a.ok("POST", f"/alerts/{alert}/escalate", json={}))["id"]
    ev = (await upload(a, inc)).json()["id"]
    run = (await a.ok("POST", "/simulator/runs", json={"scenario": "normal_activity", "account_id": str(acme.account_id)}))["id"]

    r = await sign_in(rival, "org_admin")
    who = {"assignee_id": None}
    attempts = [
        ("GET", f"/transactions/{t}", {}), ("GET", f"/transactions/accounts/{acme.account_id}/history", {}),
        ("GET", f"/alerts/{alert}", {}), ("POST", f"/alerts/{alert}/assign", {"json": who}),
        ("POST", f"/alerts/{alert}/status", {"json": {"status": "new"}}),
        ("POST", f"/alerts/{alert}/resolve", {"json": {"resolution": "benign"}}),
        ("POST", f"/alerts/{alert}/escalate", {"json": {}}), ("GET", f"/incidents/{inc}", {}),
        ("PATCH", f"/incidents/{inc}", {"json": {"title": "pwned"}}),
        ("POST", f"/incidents/{inc}/assign", {"json": who}),
        ("POST", f"/incidents/{inc}/notes", {"json": {"body": "pwned"}}), ("GET", f"/incidents/{inc}/timeline", {}),
        ("POST", f"/incidents/{inc}/alerts", {"json": {"alert_ids": [alert]}}),
        ("POST", f"/incidents/{inc}/resolve", {"json": {"resolution": "inconclusive", "summary": "x" * 20}}),
        ("GET", f"/evidence/{ev}", {}), ("GET", f"/evidence/{ev}/download", {}), ("POST", f"/evidence/{ev}/verify", {}),
        ("GET", f"/reports/incidents/{inc}.pdf", {}), ("GET", f"/reports/incidents/{inc}.csv", {}),
        ("GET", f"/simulator/runs/{run}", {}), ("GET", f"/simulator/runs/{run}/stream", {}),
        ("POST", f"/simulator/runs/{run}/stop", {}),
        ("PATCH", f"/users/{acme.users['viewer']}", {"json": {"role": "org_admin"}}),
        ("POST", "/simulator/runs", {"json": {"scenario": "normal_activity", "account_id": str(acme.account_id)}}),
    ]
    for method, path, kw in attempts:
        res = await r(method, path, **kw)
        assert res.status_code == 404, f"{method} {path} -> {res.status_code}"
    assert (await upload(r, inc)).status_code == 404
    mine = await r.ok("POST", "/incidents", json={"title": "Rival case"})
    assert (await r("POST", f"/incidents/{mine['id']}/alerts", json={"alert_ids": [alert]})).status_code == 404
    # Ingesting against a foreign account or beneficiary fails as "unknown".
    assert (await r("POST", "/transactions", json=txn(acme, "steal"))).status_code == 422
    assert (await r("POST", "/transactions", json=txn(rival, "x", beneficiary_id=str(acme.beneficiary_id)))).status_code == 422


async def test_lists_exports_and_search_stay_inside_the_tenant(sign_in, acme, rival):
    await raise_alert(await sign_in(acme), acme)
    r = await sign_in(rival, "org_admin")
    for path in ("/transactions", "/auth-events", "/alerts", "/incidents", "/evidence"):
        assert (await r.ok("GET", path))["total"] == 0
    assert (await r.ok("GET", "/search", params={"q": "acme"})) == []
    assert (await r.ok("GET", "/fraud/dashboard"))["kpis"]["transactions"] == 0
    assert "acme" not in (await r("GET", "/reports/transactions.csv")).text.lower()
    assert all("rival" in u["email"] for u in await r.ok("GET", "/users"))
    assert all("acme" not in (x["actor_email"] or "") for x in (await r.ok("GET", "/audit-logs"))["items"])


async def test_same_event_id_is_independent_per_tenant(sign_in, acme, rival):
    for t in (acme, rival):
        assert (await (await sign_in(t))("POST", "/transactions", json=txn(t, "same"))).status_code == 201


async def test_switching_to_a_foreign_organization_is_refused(http, sign_in, acme, rival):
    await sign_in(acme, "org_admin")
    r = await http.post("/api/v1/auth/switch-org", json={"organization_id": str(rival.org_id)},
                        headers={"X-CSRF-Token": http.cookies["fs_csrf"]})
    assert r.status_code == 404


# -- role enforcement --------------------------------------------------------------------------
X = str(uuid.UUID(int=1))
GUARDED = [
    ("GET", "/fraud/dashboard", "dashboard:read"), ("GET", "/transactions", "transactions:read"),
    ("GET", "/auth-events", "auth_events:read"), ("GET", "/fraud/models", "detection:read"),
    ("GET", "/fraud/network", "detection:read"), ("POST", "/detection-rules/backtest", "rules:manage"),
    ("GET", "/detection-rules", "detection:read"), ("GET", "/alerts", "alerts:read"),
    ("GET", "/incidents", "incidents:read"), ("GET", "/evidence", "evidence:read"),
    ("GET", "/reports/history", "reports:export"), ("GET", "/reports/transactions.csv", "reports:export"),
    ("GET", "/audit-logs", "audit:read"), ("GET", "/audit-logs/verify-chain", "audit:read"),
    ("GET", "/users", "users:read"), ("GET", "/simulator/runs", "simulator:run"),
    ("POST", "/transactions", "events:ingest"), ("POST", "/transactions/batch", "events:ingest"),
    ("POST", "/transactions/beneficiaries", "events:ingest"), ("POST", "/auth-events", "events:ingest"),
    ("GET", "/users/invitations", "users:manage"), ("POST", "/users/invitations", "users:manage"),
    ("POST", "/users/invitations/cancel", "users:manage"), ("PATCH", f"/users/{X}", "users:manage"),
    ("GET", "/organizations/api-keys", "org:manage"), ("POST", "/organizations/api-keys", "org:manage"),
    ("DELETE", f"/organizations/api-keys/{X}", "org:manage"),
    ("PATCH", "/organizations/current", "org:manage"), ("PATCH", "/detection-rules/FS-001", "rules:manage"),
    ("PUT", "/detection-rules/weights", "rules:manage"), ("POST", "/fraud/models/train", "ml:manage"),
    ("POST", f"/fraud/models/{X}/activate", "ml:manage"), ("POST", f"/alerts/{X}/assign", "alerts:write"),
    ("POST", "/alerts/assign", "alerts:write"), ("POST", f"/alerts/{X}/resolve", "alerts:write"),
    ("POST", f"/alerts/{X}/escalate", "alerts:write"), ("POST", "/incidents", "incidents:write"),
    ("PATCH", f"/incidents/{X}", "incidents:write"), ("POST", f"/incidents/{X}/notes", "incidents:write"),
    ("POST", f"/incidents/{X}/resolve", "incidents:write"), ("POST", "/evidence", "evidence:write"),
    ("GET", f"/evidence/{X}/download", "evidence:read"), ("POST", "/simulator/runs", "simulator:run"),
    ("POST", "/simulator/reset", "simulator:run"),
]


@pytest.mark.parametrize("role", ROLES)
async def test_permission_matrix(sign_in, acme, role):
    api, allowed = await sign_in(acme, role), permissions_for(role)
    for method, path, needed in GUARDED:
        status = (await api(method, path)).status_code
        if needed in allowed:
            assert status != 403, f"{role} should be allowed: {method} {path}"
        else:
            assert status == 403, f"{role} must be refused: {method} {path} -> {status}"


async def test_every_route_needs_a_token(anon):
    """Walks the real route table, so a new endpoint without a guard fails this test."""
    public = {"/auth/login", "/auth/refresh", "/auth/logout", "/auth/switch-org", "/health/live", "/health/ready",
              "/auth/options", "/auth/login/code", "/auth/forgot-password", "/auth/reset-password", "/auth/register",
              "/auth/register/confirm", "/auth/invitation", "/auth/invitation/accept",
              "/auth/demo"}  # answers 404 unless FS_DEMO_VISITOR_EMAIL is set; see test_demo_visitor.py
    checked = 0
    for path, ops in app.openapi()["paths"].items():
        short = path.removeprefix(get_settings().api_prefix)
        if short in public:
            continue
        for method in ops:
            url = short
            for part in ("transaction_id", "account_id", "alert_id", "incident_id", "evidence_id", "assessment_id",
                         "model_id", "run_id", "user_id", "session_id", "key_id"):
                url = url.replace("{" + part + "}", X)
            r = await anon(method.upper(), url.replace("{code}", "FS-001"))
            assert r.status_code == 401, f"{method} {short} -> {r.status_code}"
            checked += 1
    assert checked > 50


async def test_role_in_the_token_is_not_trusted(http, sign_in, acme, owner):
    """Demotion applies at once, although the token still says org_admin."""
    admin = await sign_in(acme, "org_admin")
    async with owner() as db:
        db.info["org_id"] = acme.org_id
        await db.execute(text("UPDATE user_roles SET role_id = (SELECT id FROM roles WHERE code = 'viewer') "
                              "WHERE user_id = :u"), {"u": acme.users["org_admin"]})
        await db.commit()
    assert (await admin("GET", "/users")).status_code == 403


# -- responses ---------------------------------------------------------------------------------
async def test_security_headers_and_request_id(anon):
    r = await anon("GET", "/health/live", headers={"X-Request-ID": "bad id\r\n"[:6]})
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
    assert "default-src 'none'" in r.headers["content-security-policy"]
    assert r.headers["cache-control"] == "no-store" and len(r.headers["x-request-id"]) == 32


async def test_unexpected_errors_do_not_leak_details(anon, monkeypatch):
    async def boom():
        raise RuntimeError("secret connection string")
        yield

    app.dependency_overrides[get_db] = boom
    try:
        r = await anon("POST", "/auth/login", json={"email": "a@b.co", "password": "x"})
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 500 and "secret" not in r.text and r.json()["error"]["code"] == "internal_error"


async def test_failed_health_check_hides_the_cause(anon, monkeypatch):
    def broken():
        raise RuntimeError("redis://user:pw@host")

    monkeypatch.setattr(health, "get_redis", broken)
    r = await anon("GET", "/health/ready")
    assert r.status_code == 503 and "pw" not in r.text and not r.json()["checks"]["redis"]["ok"]


async def test_api_rate_limit(sign_in, acme, monkeypatch):
    api = await sign_in(acme)
    monkeypatch.setattr(get_settings(), "api_rate_per_minute", 3)
    codes = [(await api("GET", "/auth/me")).status_code for _ in range(8)]
    assert codes[0] == 200 and 429 in codes

"""Simulator, detection configuration, models, dashboard, administration."""

import json

import pytest
from sqlalchemy import text

from app.db.session import tenant_session
from app.ml import training
from tests.conftest import PASSWORD, wait_for
from tests.integration.test_cases import raise_alert
from tests.integration.test_ingestion import txn


async def run_scenario(api, tenant, scenario, **kw):
    run = await api.ok("POST", "/simulator/runs", json={
        "scenario": scenario, "account_id": str(tenant.account_id), "events_per_minute": 600} | kw)

    async def finished():
        d = await api.ok("GET", f"/simulator/runs/{run['id']}")
        return d if d["run"]["status"] != "running" else None

    return await wait_for(finished)


EXPECTED = {"normal_activity": None, "new_beneficiary_high_value": "FS-003", "account_takeover": "FS-009",
            "repeated_failed_auth": "FS-004", "transaction_burst": "FS-002", "unusual_device": None,
            "auth_anomaly_transfer": "FS-009", "unusual_behaviour": "FS-007"}


@pytest.mark.parametrize(("scenario", "rule"), EXPECTED.items())
async def test_each_scenario_produces_its_documented_result(sign_in, acme, scenario, rule):
    api = await sign_in(acme)
    d = await run_scenario(api, acme, scenario)
    assert d["run"]["status"] == "completed"
    assert d["run"]["events_generated"] == d["run"]["events_total"] == len(d["events"])
    assert all(e["label"] == "SIMULATED" for e in d["events"])
    alerts = (await api.ok("GET", "/alerts"))["items"]
    if rule is None:
        assert alerts == []
    else:
        assert len(alerts) == 1 and rule in alerts[0]["triggered_rules"] and alerts[0]["is_simulated"]
    if scenario == "account_takeover":
        assert alerts[0]["severity"] == "CRITICAL"
    if scenario == "unusual_device":
        assert any("FS-005" in e["rules"] for e in d["events"])


async def test_stream_delivers_every_event(sign_in, acme):
    api = await sign_in(acme)
    run = await api.ok("POST", "/simulator/runs", json={
        "scenario": "repeated_failed_auth", "account_id": str(acme.account_id), "events_per_minute": 600})
    r = await api("GET", f"/simulator/runs/{run['id']}/stream")
    items = [json.loads(b.split("data: ")[1]) for b in r.text.split("\n\n") if b.startswith("event: item")]
    assert len(items) == run["events_total"] and len({i["id"] for i in items}) == len(items)
    assert '"status":"completed"' in r.text


async def test_stop_then_reset(sign_in, acme):
    api = await sign_in(acme)
    body = {"scenario": "account_takeover", "account_id": str(acme.account_id), "events_per_minute": 6}
    run = await api.ok("POST", "/simulator/runs", json=body)
    assert (await api("POST", "/simulator/runs", json=body)).status_code == 409
    assert (await api("POST", "/simulator/reset")).status_code == 409
    assert (await api.ok("POST", f"/simulator/runs/{run['id']}/stop"))["status"] == "stopped"
    assert (await api("POST", f"/simulator/runs/{run['id']}/stop")).status_code == 409


async def test_reset_keeps_case_records_and_real_events(sign_in, acme):
    api = await sign_in(acme)
    await api.ok("POST", "/transactions", json=txn(acme, "real", 5000))
    await run_scenario(api, acme, "account_takeover")
    kept = (await api.ok("GET", "/alerts"))["items"][0]["id"]
    inc = await api.ok("POST", f"/alerts/{kept}/escalate", json={})
    kept_events = len((await api.ok("GET", f"/alerts/{kept}"))["events"])
    out = await api.ok("POST", "/simulator/reset")
    assert out["kept_for_incidents"] == kept_events
    assert (await api.ok("GET", f"/incidents/{inc['id']}"))["alert_count"] == 1
    assert len((await api.ok("GET", f"/alerts/{kept}"))["events"]) == kept_events
    assert (await api.ok("GET", "/transactions", params={"q": "real"}))["total"] == 1


async def test_reset_restores_a_clean_slate_so_runs_repeat(sign_in, acme):
    api = await sign_in(acme)

    async def scores():
        d = await run_scenario(api, acme, "account_takeover", seed=9)
        return [(e["kind"], e["title"], e["risk_score"], e["rules"]) for e in d["events"]]

    first = await scores()
    await api.ok("POST", "/simulator/reset")
    assert (await api.ok("GET", "/alerts"))["total"] == 0
    assert (await api.ok("GET", "/transactions"))["total"] == 0
    assert await scores() == first


async def test_rule_changes_take_effect_and_are_audited(sign_in, acme):
    mgr = await sign_in(acme, "security_manager")
    r = await mgr.ok("PATCH", "/detection-rules/FS-002", json={"thresholds": {"count": 2}})
    assert r["version"] == 2
    await mgr.ok("POST", "/transactions", json=txn(acme, "1", 2))
    assert (await mgr.ok("POST", "/transactions", json=txn(acme, "2", 1)))["alert_id"]
    await mgr.ok("PATCH", "/detection-rules/FS-002", json={"enabled": False})
    assert (await mgr.ok("POST", "/transactions", json=txn(acme, "3", 0)))["risk_score"] == 0
    assert (await mgr.ok("GET", "/audit-logs", params={"category": "rule"}))["total"] == 2
    for bad in ({"count": 1}, {"count": 2.5}, {"nope": 1}):
        assert (await mgr("PATCH", "/detection-rules/FS-002", json={"thresholds": bad})).status_code == 422


async def test_weights_must_total_100(sign_in, acme):
    mgr = await sign_in(acme, "security_manager")
    w = {x["factor"]: x["weight"] for x in await mgr.ok("GET", "/detection-rules/weights")}
    assert (await mgr("PUT", "/detection-rules/weights", json={"weights": w | {"unusual_amount": 21}})).status_code == 422
    assert (await mgr("PUT", "/detection-rules/weights", json={"weights": {"unusual_amount": 100}})).status_code == 422
    new = w | {"unusual_amount": 30, "unusual_timing": 0}
    await mgr.ok("PUT", "/detection-rules/weights", json={"weights": new})
    out = await mgr.ok("POST", "/transactions", json=txn(acme, amount="600000"))
    ra = (await mgr.ok("GET", f"/transactions/{out['id']}"))["assessment"]
    assert next(f for f in ra["factors"] if f["factor"] == "unusual_amount")["contribution"] == 30


async def test_training_needs_enough_data(sign_in, acme):
    mgr = await sign_in(acme, "security_manager")
    r = await mgr("POST", "/fraud/models/train", json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "insufficient_data"


async def test_model_lifecycle(sign_in, acme, monkeypatch):
    mgr = await sign_in(acme, "security_manager")
    monkeypatch.setattr(training, "MIN_ROWS", 30)
    for i in range(40):
        big = i % 8 == 7
        await mgr.ok("POST", "/transactions", json=txn(acme, f"m{i}", 40 * 90 - i * 90,
                                                       amount="500000" if big else "900"))
    async with tenant_session(acme.org_id) as db:
        await db.execute(text("UPDATE transactions SET sim_label = CASE WHEN amount > 1000 THEN 'fraud' ELSE 'normal' END"))
        await db.commit()
    r = await mgr("POST", "/fraud/models/train", json={"algorithm": "logistic_regression"})
    assert r.json()["error"]["code"] == "insufficient_labels"
    m = await mgr.ok("POST", "/fraud/models/train", json={"contamination": 0.1})
    assert m["version"] == 1 and not m["is_active"] and m["metrics"]["holdout_rows"] == 12
    t = m["metrics"]
    assert t["tp"] + t["fp"] + t["fn"] + t["tn"] == 12

    await mgr.ok("POST", f"/fraud/models/{m['id']}/activate")
    out = await mgr.ok("POST", "/transactions", json=txn(acme, "scored", 0, amount="500000"))
    ra = (await mgr.ok("GET", f"/transactions/{out['id']}"))["assessment"]
    assert 0 <= ra["model_score"] <= 1
    assert ra["score"] == round(sum(f["contribution"] for f in ra["factors"]))  # model score is separate
    assert (await mgr.ok("GET", f"/fraud/models/{m['id']}/predictions"))["total"] == 1

    second = await mgr.ok("POST", "/fraud/models/train", json={})
    await mgr.ok("POST", f"/fraud/models/{second['id']}/activate")
    active = [x["version"] for x in await mgr.ok("GET", "/fraud/models") if x["is_active"]]
    assert active == [2]


async def test_tampered_model_file_is_never_loaded(sign_in, acme, monkeypatch):
    from app.core.config import get_settings

    mgr = await sign_in(acme, "security_manager")
    monkeypatch.setattr(training, "MIN_ROWS", 10)
    for i in range(12):
        await mgr.ok("POST", "/transactions", json=txn(acme, f"m{i}", 2000 - i * 90))
    m = await mgr.ok("POST", "/fraud/models/train", json={})
    await mgr.ok("POST", f"/fraud/models/{m['id']}/activate")
    next(get_settings().model_dir.rglob("*.joblib")).write_bytes(b"malicious pickle")
    out = await mgr.ok("POST", "/transactions", json=txn(acme, "after", 0))  # rules keep working
    assert (await mgr.ok("GET", f"/transactions/{out['id']}"))["assessment"]["model_score"] is None


async def test_dashboard_numbers_match_the_data(sign_in, acme):
    api = await sign_in(acme)
    await raise_alert(api, acme)
    await api.ok("POST", "/transactions", json=txn(acme, "big", 0, amount="800000"))
    d = await api.ok("GET", "/fraud/dashboard")
    assert d["kpis"]["transactions"] == 6 and d["kpis"]["value"] == 800_500
    assert d["open_alerts"] == 1 and d["open_incidents"] == 0
    assert sum(x["count"] for x in d["risk_distribution"]) == 6
    assert sum(b["transactions"] for b in d["trend"]) == 6 and len(d["trend"]) in (7, 8)
    assert d["performance"]["rules"]["precision"] is None  # nothing labelled, so nothing is claimed
    await api.ok("GET", "/fraud/analytics")
    s = await api.ok("GET", "/auth-events/stats")
    assert len(s["hourly_logins"]) == 24
    assert (await api("GET", "/fraud/dashboard", params={"date_from": "2020-01-01T00:00:00Z"})).status_code == 422


async def test_user_administration(sign_in, acme, http):
    admin = await sign_in(acme, "org_admin")
    new = {"email": "New@acme.example", "full_name": "New Person", "role": "viewer", "password": PASSWORD}
    u = await admin.ok("POST", "/users", json=new)
    assert (await admin("POST", "/users", json=new | {"email": "new@acme.example"})).status_code == 409
    assert (await admin("POST", "/users", json=new | {"email": "b@acme.example", "password": "weak"})).status_code == 422
    r = await http.post("/api/v1/auth/login", json={"email": "new@acme.example", "password": PASSWORD})
    token = {"Authorization": f"Bearer {r.json()['access_token']}"}
    await admin.ok("PATCH", f"/users/{u['id']}", json={"is_active": False})
    assert (await http.get("/api/v1/auth/me", headers=token)).status_code == 401  # effective immediately
    me = str(acme.users["org_admin"])
    assert (await admin("PATCH", f"/users/{me}", json={"role": "viewer"})).status_code == 409


async def test_organization_settings_change_alerting(sign_in, acme):
    admin = await sign_in(acme, "org_admin")
    assert (await admin("PATCH", "/organizations/current", json={"timezone": "Mars/Base"})).status_code == 422
    await admin.ok("PATCH", "/organizations/current", json={"alert_threshold": 20, "audit_reads": True})
    out = await admin.ok("POST", "/transactions", json=txn(acme, amount="800000"))
    assert out["alert_id"]
    await admin.ok("GET", f"/transactions/{out['id']}")
    assert (await admin.ok("GET", "/audit-logs", params={"q": "transaction.viewed"}))["total"] == 1


async def test_search_and_notifications(sign_in, acme):
    api = await sign_in(acme)
    await run_scenario(api, acme, "account_takeover")
    assert {x["type"] for x in await api.ok("GET", "/search", params={"q": "Holder"})} >= {"alert", "transaction", "account"}
    ref = (await api.ok("GET", "/alerts"))["items"][0]["reference"]
    assert (await api.ok("GET", "/search", params={"q": ref}))[0]["title"].startswith(ref)
    n = await api.ok("GET", "/notifications")
    assert n["unread"] == 1
    await api("POST", "/notifications/seen")
    assert (await api.ok("GET", "/notifications"))["unread"] == 0


async def test_health(anon):
    assert (await anon.ok("GET", "/health/live"))["status"] == "ok"
    ready = await anon.ok("GET", "/health/ready")
    assert ready["status"] == "ok" and set(ready["checks"]) == {"database", "migrations", "redis"}

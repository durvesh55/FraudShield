"""Fraud network and rule backtesting, on events that went through the real pipeline."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.detection.context import Baseline, EventContext
from app.models import BankAccount
from app.repositories import network
from app.services import backtest
from app.services.auth import bind_context
from tests.integration.test_ingestion import auth, txn
from tests.integration.test_platform import run_scenario


@pytest.fixture
def customers(owner):
    async def add(tenant, n):
        refs = [f"{tenant.account_ref}-{i}" for i in range(n)]
        async with owner() as db:
            await bind_context(db, org_id=tenant.org_id, user_id=None)
            db.add_all(BankAccount(id=uuid.uuid4(), organization_id=tenant.org_id, account_ref=r, holder_name=f"Extra {r}",
                                   account_number_masked="XXXXXXXX0000", is_simulated=True, baseline={}) for r in refs)
            await db.commit()
        return refs
    return add


async def groups(api):
    return await api.ok("GET", "/fraud/network")


async def test_mule_ring_raises_no_alert_but_the_network_shows_it(sign_in, acme, rival, customers):
    api = await sign_in(acme)
    refs = await customers(acme, 5)
    d = await run_scenario(api, acme, "mule_ring")
    assert d["run"]["status"] == "completed" and d["run"]["events_generated"] == 16
    assert (await api.ok("GET", "/alerts"))["total"] == 0

    out = await groups(api)
    assert out["total_groups"] == 1
    g = out["groups"][0]
    assert len(g["customers"]) == 4 and {c["account_ref"] for c in g["customers"]} <= {acme.account_ref, *refs}
    assert {s["kind"]: s["customers"] for s in g["shared"]} == {"device": 4, "ip": 4, "payee": 4}
    assert (g["transfers"], g["transfers_alerted"], g["is_simulated"]) == (4, 0, True)
    assert g["value"] == pytest.approx(sum(float(t["amount"]) for t in g["recent_transfers"]))
    assert g["value"] == pytest.approx(next(s["amount"] for s in g["shared"] if s["kind"] == "payee"))
    assert len(g["links"]) == 12
    assert (await groups(await sign_in(rival)))["total_groups"] == 0


async def test_ring_needs_enough_customers(sign_in, acme):
    api = await sign_in(acme)
    r = await api("POST", "/simulator/runs", json={"scenario": "mule_ring", "account_id": str(acme.account_id)})
    assert r.status_code == 422 and r.json()["error"]["code"] == "too_few_accounts"


async def test_unrelated_customers_and_widely_shared_things_form_no_group(sign_in, acme, customers, monkeypatch):
    api = await sign_in(acme)
    refs = await customers(acme, 3)
    for i, ref in enumerate(refs):  # nothing in common
        await api.ok("POST", "/auth-events", json=auth(acme, f"own{i}", 9, account_ref=ref, device_id=f"d{i}",
                                                       ip_address=f"10.9.{i}.1"))
    assert (await groups(api))["total_groups"] == 0
    for i, ref in enumerate(refs):  # the same office address
        await api.ok("POST", "/auth-events", json=auth(acme, f"wifi{i}", 5, account_ref=ref, device_id=f"d{i}",
                                                       ip_address="10.8.0.1"))
    found = (await groups(api))["groups"]
    assert len(found) == 1 and [s["kind"] for s in found[0]["shared"]] == ["ip"]
    assert found[0]["shared"][0]["failures"] == 3 and found[0]["transfers"] == 0
    monkeypatch.setattr(network, "HUB_LIMIT", 2)
    out = await groups(api)
    assert (out["total_groups"], out["ignored_hubs"]) == (0, 1)


async def test_backtest_shows_the_effect_and_saves_nothing(sign_in, acme):
    api = await sign_in(acme, "security_manager")
    await api.ok("POST", "/transactions", json=txn(acme, "small", 9))
    await api.ok("POST", "/transactions", json=txn(acme, "large", 0, amount="150000"))
    before = await api.ok("GET", "/detection-rules")

    same = await api.ok("POST", "/detection-rules/backtest", json={"days": 7})
    assert same["transactions"] == 2 and same["changes"] == [] and same["current"] == same["proposed"]
    assert same["labelled"] == 0 and same["current"]["performance"]["precision"] is None

    change = {"days": 7, "rules": {"FS-001": {"alert_always": True, "thresholds": {"absolute_amount": 100_000}}}}
    d = await api.ok("POST", "/detection-rules/backtest", json=change)
    assert (d["newly_flagged"], d["no_longer_flagged"]) == (1, 0)
    assert d["proposed"]["alerts"] == d["current"]["alerts"] + 1
    c = d["changes"][0]
    assert c["amount"] == "150000.00" and c["now_flagged"] and c["score_after"] > c["score_before"]
    assert await api.ok("GET", "/detection-rules") == before
    assert (await api.ok("GET", "/alerts"))["total"] == 0


async def test_backtest_predicts_what_the_live_engine_then_does(sign_in, acme):
    api = await sign_in(acme, "security_manager")
    await run_scenario(api, acme, "account_takeover")
    live = (await api.ok("GET", "/alerts"))["total"]
    now = await api.ok("POST", "/detection-rules/backtest", json={"days": 7})
    assert now["current"]["alerts"] == live == 1
    off = {c: {"enabled": False} for c in [r["code"] for r in await api.ok("GET", "/detection-rules")]}
    d = await api.ok("POST", "/detection-rules/backtest", json={"days": 7, "rules": off})
    assert d["proposed"]["alerts"] == 0 and d["no_longer_flagged"] >= 1
    assert d["proposed"]["performance"]["recall"] == 0


@pytest.mark.parametrize(("body", "status"), [
    ({"rules": {"FS-999": {"enabled": False}}}, 404), ({"rules": {"FS-001": {"thresholds": {"nope": 1}}}}, 422),
    ({"rules": {"FS-001": {"thresholds": {"min_amount": -5}}}}, 422), ({"weights": {"velocity": 100}}, 422),
    ({"days": 400}, 422)])
async def test_backtest_rejects_invalid_changes(sign_in, acme, body, status):
    api = await sign_in(acme, "security_manager")
    assert (await api("POST", "/detection-rules/backtest", json=body)).status_code == status


async def test_network_says_which_alerts_are_already_in_an_investigation(sign_in, acme, customers):
    api = await sign_in(acme)
    await customers(acme, 3)
    await run_scenario(api, acme, "account_takeover")
    await run_scenario(api, acme, "mule_ring")
    alert = (await api.ok("GET", "/alerts"))["items"][0]["id"]

    async def mine():
        people = [c for g in (await groups(api))["groups"] for c in g["customers"]]
        return next(c for c in people if c["account_ref"] == acme.account_ref)["open_alerts"]

    assert [(a["id"], a["incident_id"]) for a in await mine()] == [(alert, None)]
    case = await api.ok("POST", f"/alerts/{alert}/escalate", json={})
    assert (await mine())[0]["incident_id"] == case["id"]


async def test_backtest_limit_counts_devices_and_payees(sign_in, acme, monkeypatch):
    api = await sign_in(acme, "security_manager")
    for i in range(3):  # three events leave three devices and three networks behind
        await api.ok("POST", "/auth-events", json=auth(acme, f"dev{i}", 9 - i, device_id=f"d{i}",
                                                       ip_address=f"10.9.{i}.1", outcome="success"))
    monkeypatch.setattr(backtest, "MAX_EVENTS", 5)
    r = await api("POST", "/detection-rules/backtest", json={"days": 7})
    assert r.status_code == 422 and r.json()["error"]["code"] == "range_too_large"
    monkeypatch.setattr(backtest, "MAX_EVENTS", 100)
    await api.ok("POST", "/detection-rules/backtest", json={"days": 7})


async def test_backtests_are_limited_across_organizations(sign_in, acme, monkeypatch):
    api = await sign_in(acme, "security_manager")
    monkeypatch.setattr(backtest, "_running", {uuid.uuid4() for _ in range(backtest.MAX_RUNNING)})
    r = await api("POST", "/detection-rules/backtest", json={"days": 7})
    assert r.status_code == 409 and r.json()["error"]["code"] == "backtest_running"


def test_access_check_does_not_scan_every_device():
    class NoScan(dict):
        def items(self):
            raise AssertionError("scanned all devices")
        values = __iter__ = items

    at = datetime(2026, 12, 1, tzinfo=UTC)
    h = backtest.History("A")
    h.see("device", "old", at)
    h.see("device", "late", at + timedelta(days=9))
    h.seen = NoScan(h.seen)

    def new(device, days):
        ctx = EventContext(kind="auth_event", occurred_at=at + timedelta(days=days), baseline=Baseline(),
                           local_hour=9, device_id=device, ip_address=None, failed_auth={})
        return backtest._access(h, ctx, 24)[0]

    assert [new("old", 5), new("unknown", 5), new("late", 9.5), new("late", 11), new("old", 0)] == [
        False, True, True, False, False]

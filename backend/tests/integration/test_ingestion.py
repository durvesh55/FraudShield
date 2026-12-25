import asyncio
from datetime import timedelta

import pytest

from app.db.base import utcnow


def txn(tenant, event_id="t-1", minutes_ago=5, **kw):
    # Noon today or yesterday in the tenant's timezone keeps timing rules out of the way.
    at = (utcnow() - timedelta(days=1)).replace(hour=6, minute=30, second=0, microsecond=0)
    return {"external_event_id": event_id, "account_ref": tenant.account_ref, "amount": "1200.50",
            "channel": "mobile", "occurred_at": (at - timedelta(minutes=minutes_ago)).isoformat(),
            "device_id": "known-device", "ip_address": "10.1.1.7", "beneficiary_id": str(tenant.beneficiary_id)} | kw


def auth(tenant, event_id, minutes_ago, **kw):
    base = txn(tenant, event_id, minutes_ago)
    return {k: base[k] for k in ("external_event_id", "account_ref", "occurred_at")} | {
        "event_type": "login", "outcome": "failure", "device_id": "evil", "ip_address": "100.64.3.3"} | kw


async def test_ordinary_transaction_is_low_risk(sign_in, acme):
    api = await sign_in(acme)
    r = await api("POST", "/transactions", json=txn(acme))
    assert r.status_code == 201
    assert r.json() | {"id": None} == {"id": None, "external_event_id": "t-1", "duplicate": False,
                                       "risk_score": 0, "risk_level": "LOW", "alert_id": None}
    detail = await api.ok("GET", f"/transactions/{r.json()['id']}")
    assert detail["amount"] == "1200.50" and detail["is_simulated"] is False


async def test_replay_returns_the_original_and_conflict_is_409(sign_in, acme):
    api = await sign_in(acme)
    first = await api("POST", "/transactions", json=txn(acme))
    again = await api("POST", "/transactions", json=txn(acme))
    assert again.status_code == 200
    assert again.json()["duplicate"] is True and again.json()["id"] == first.json()["id"]
    changed = await api("POST", "/transactions", json=txn(acme, amount="9.00"))
    assert changed.status_code == 409 and changed.json()["error"]["code"] == "event_id_conflict"
    assert (await api.ok("GET", "/transactions"))["total"] == 1


async def test_simultaneous_duplicates_create_one_row(sign_in, acme):
    api = await sign_in(acme)
    results = await asyncio.gather(*[api("POST", "/transactions", json=txn(acme)) for _ in range(8)])
    assert sorted(r.status_code for r in results) == [200] * 7 + [201]
    assert (await api.ok("GET", "/transactions"))["total"] == 1


async def test_takeover_becomes_one_critical_alert(sign_in, acme):
    api = await sign_in(acme)
    for i in range(4):
        await api.ok("POST", "/auth-events", json=auth(acme, f"f{i}", 40 - i))
    await api.ok("POST", "/auth-events", json=auth(acme, "reset", 30, event_type="password_reset", outcome="success"))
    await api.ok("POST", "/auth-events", json=auth(acme, "in", 29, outcome="success"))
    base = txn(acme, "ben", 20)
    ben = await api.ok("POST", "/transactions/beneficiaries", json={
        "external_event_id": "ben", "account_ref": acme.account_ref, "occurred_at": base["occurred_at"],
        "name": "Mule", "bank_name": "X", "ifsc": "HDFC0001234", "account_number_last4": "1111"})
    out = await api.ok("POST", "/transactions", json=txn(
        acme, "big", 10, amount="800000", beneficiary_id=ben["id"], device_id="evil", ip_address="100.64.3.3"))
    # 20 amount + 15 beneficiary + 15 device + 15 authentication + 10 behaviour; midday, single transfer
    assert out["risk_score"] == 75 and out["risk_level"] == "HIGH"
    alerts = await api.ok("GET", "/alerts")
    assert alerts["total"] == 1
    a = await api.ok("GET", f"/alerts/{alerts['items'][0]['id']}")
    assert a["risk_score"] == 75 and a["event_count"] == 2  # 4th failed login, then the transfer
    assert {"FS-001", "FS-003", "FS-004", "FS-005", "FS-008", "FS-009", "FS-010"} == set(a["triggered_rules"])
    factors = a["top_assessment"]["factors"]
    assert sum(f["contribution"] for f in factors) == 75


async def test_concurrent_suspicious_events_share_one_alert(sign_in, acme):
    api = await sign_in(acme)
    out = await asyncio.gather(*[api.ok("POST", "/transactions", json=txn(acme, f"b{i}", 5, amount="100"))
                                 for i in range(10)])
    assert len({o["alert_id"] for o in out if o["alert_id"]}) == 1
    alerts = await api.ok("GET", "/alerts")
    assert alerts["total"] == 1 and alerts["items"][0]["event_count"] == 6  # the 5th to the 10th


async def test_events_more_than_a_day_apart_open_separate_alerts(sign_in, acme):
    api = await sign_in(acme)
    for day in (3, 0):
        for i in range(5):
            await api.ok("POST", "/transactions", json=txn(acme, f"d{day}-{i}", day * 1440 + 9 - i, amount="100"))
    assert (await api.ok("GET", "/alerts"))["total"] == 2


async def test_a_failed_login_never_makes_a_device_trusted(sign_in, acme):
    api = await sign_in(acme)
    await api.ok("POST", "/auth-events", json=auth(acme, "old-fail", 3 * 1440))
    out = await api.ok("POST", "/auth-events", json=auth(acme, "now", 1, outcome="success"))
    assert out["risk_score"] == 15  # still an unrecognised device and network


async def test_batch_is_atomic(sign_in, acme):
    api = await sign_in(acme)
    bad = await api("POST", "/transactions/batch", json={"events": [
        txn(acme, "ok"), txn(acme, "bad", account_ref="missing")]})
    assert bad.status_code == 422
    assert (await api.ok("GET", "/transactions"))["total"] == 0
    good = await api.ok("POST", "/transactions/batch", json={"events": [txn(acme, "a"), txn(acme, "b")]})
    assert len(good) == 2


@pytest.mark.parametrize("change", [
    {"amount": "0"}, {"amount": "-5"}, {"amount": "1.234"}, {"amount": "NaN"}, {"currency": "rupees"},
    {"channel": "pigeon"}, {"ip_address": "not-an-ip"}, {"occurred_at": "2026-01-01T00:00:00"},
    {"occurred_at": "2999-01-01T00:00:00Z"}, {"external_event_id": "has space"}, {"organization_id": "x"},
    {"is_simulated": True}, {"sim_label": "normal"}])
async def test_invalid_transactions_are_rejected(sign_in, acme, change):
    api = await sign_in(acme)
    r = await api("POST", "/transactions", json=txn(acme, **change))
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error" and r.json()["error"]["request_id"]


@pytest.mark.parametrize("extra", [{"otp": "123456"}, {"otp_value": "123456"}, {"password": "x"}])
async def test_otp_and_password_values_are_refused(sign_in, acme, extra):
    api = await sign_in(acme)
    r = await api("POST", "/auth-events", json=auth(acme, "o", 1, event_type="otp_verification") | extra)
    assert r.status_code == 422
    assert "123456" not in r.text  # nor echoed back


async def test_list_filters_sorting_and_literal_search(sign_in, acme):
    api = await sign_in(acme)
    for i, amount in enumerate(["100", "300", "200"]):
        await api.ok("POST", "/transactions", json=txn(acme, f"s_{i}", i * 90, amount=amount))
    rows = (await api.ok("GET", "/transactions", params={"sort": "-amount"}))["items"]
    assert [r["amount"] for r in rows] == ["300.00", "200.00", "100.00"]
    assert (await api.ok("GET", "/transactions", params={"min_amount": 150, "max_amount": 250}))["total"] == 1
    assert (await api.ok("GET", "/transactions", params={"q": "%"}))["total"] == 0  # wildcards are literal
    assert (await api.ok("GET", "/transactions", params={"q": "s_1"}))["total"] == 1
    page = await api.ok("GET", "/transactions", params={"page": 2, "page_size": 2})
    assert page["total"] == 3 and len(page["items"]) == 1
    assert (await api("GET", "/transactions", params={"sort": "amount;drop table users"})).status_code == 422

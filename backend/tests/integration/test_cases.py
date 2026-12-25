import asyncio
import csv
import io

import pytest
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import tenant_session
from tests.integration.test_ingestion import txn

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"


async def raise_alert(api, tenant, prefix="x", days=0) -> str:
    out = None
    for i in range(5):
        out = await api.ok("POST", "/transactions", json=txn(tenant, f"{prefix}{i}", days * 1440 + 9 - i, amount="100"))
    return out["alert_id"]


async def upload(api, incident_id, name="proof.pdf", data=PDF):
    return await api("POST", "/evidence", data={"incident_id": incident_id, "description": "Statement"},
                     files={"file": (name, data)})


async def test_full_investigation_workflow(sign_in, acme):
    api = await sign_in(acme)
    analyst = str(acme.users["soc_analyst"])
    alert_id = await raise_alert(api, acme)

    a = await api.ok("POST", f"/alerts/{alert_id}/assign", json={"assignee_id": analyst})
    assert a["assignee"]["id"] == analyst and a["status"] == "triaged"
    inc = await api.ok("POST", f"/alerts/{alert_id}/escalate", json={})
    assert inc["status"] == "open" and inc["assignee"]["id"] == analyst and inc["alert_count"] == 1
    assert (await api.ok("GET", f"/alerts/{alert_id}"))["status"] == "escalated"
    path = f"/incidents/{inc['id']}"

    await api.ok("POST", f"{path}/notes", json={"body": "Called customer <b>twice</b>"})
    up = await upload(api, inc["id"])
    assert up.status_code == 201 and up.json()["verification_status"] == "verified"
    short = await api("POST", f"{path}/resolve", json={"resolution": "confirmed_fraud", "summary": "x"})
    assert short.status_code == 422
    done = await api.ok("POST", f"{path}/resolve", json={
        "resolution": "confirmed_fraud", "summary": "Customer confirmed the transfer was not theirs."})
    assert done["status"] == "resolved" and done["alerts"][0]["resolution"] == "true_positive"
    assert (await api("POST", f"{path}/notes", json={"body": "late"})).status_code == 409
    assert (await upload(api, inc["id"])).status_code == 409

    kinds = {(t["kind"], t["title"]) for t in await api.ok("GET", f"{path}/timeline")}
    assert {("action", "Incident opened"), ("action", "Note added"), ("action", "Evidence uploaded"),
            ("action", "Incident resolved")} <= kinds
    assert any(k == "transaction" for k, _ in kinds)

    pdf = await api("GET", f"/reports/incidents/{inc['id']}.pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF") and len(pdf.content) > 3000
    rows = list(csv.reader(io.StringIO((await api("GET", f"/reports/incidents/{inc['id']}.csv")).content.decode("utf-8-sig"))))
    assert rows[0][0] == "incident" and len(rows) > 6
    assert len(await api.ok("GET", "/reports/history")) == 2

    reopened = await api.ok("PATCH", path, json={"status": "investigating"})
    assert reopened["resolution"] is None


async def test_invalid_transitions_and_double_links(sign_in, acme):
    api = await sign_in(acme)
    alert_id = await raise_alert(api, acme)
    inc = await api.ok("POST", f"/alerts/{alert_id}/escalate", json={})
    assert (await api("POST", f"/alerts/{alert_id}/escalate", json={})).status_code == 409
    assert (await api("POST", f"/alerts/{alert_id}/status", json={"status": "new"})).status_code == 409
    assert (await api("PATCH", f"/incidents/{inc['id']}", json={"status": "closed"})).status_code == 409
    assert (await api("PATCH", f"/incidents/{inc['id']}", json={"status": "resolved"})).status_code == 422


async def test_resolving_an_alert_lets_a_new_one_open(sign_in, acme):
    api = await sign_in(acme)
    first = await raise_alert(api, acme)
    await api.ok("POST", f"/alerts/{first}/resolve", json={"resolution": "false_positive"})
    assert (await api("POST", f"/alerts/{first}/resolve", json={"resolution": "benign"})).status_code == 409
    second = await api.ok("POST", "/transactions", json=txn(acme, "again", 0, amount="100"))
    assert second["alert_id"] not in (None, first)


async def test_only_case_workers_of_the_organization_can_be_assigned(sign_in, acme, rival):
    api = await sign_in(acme)
    alert_id = await raise_alert(api, acme)
    for bad in (acme.users["viewer"], rival.users["soc_analyst"]):
        r = await api("POST", f"/alerts/{alert_id}/assign", json={"assignee_id": str(bad)})
        assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_assignee"


async def test_bulk_assign_is_all_or_nothing(sign_in, acme):
    api = await sign_in(acme)
    ids = [await raise_alert(api, acme, "p", 4), await raise_alert(api, acme, "q")]
    body = {"assignee_id": str(acme.users["soc_analyst"])}
    bad = await api("POST", "/alerts/assign", json=body | {"alert_ids": [ids[0], str(acme.org_id)]})
    assert bad.status_code == 404
    assert (await api.ok("GET", "/alerts", params={"assignee": "none"}))["total"] == 2
    await api("POST", "/alerts/assign", json=body | {"alert_ids": ids})
    assert (await api.ok("GET", "/alerts", params={"assignee": "me"}))["total"] == 2


@pytest.fixture
async def incident(sign_in, acme):
    api = await sign_in(acme)
    return api, (await api.ok("POST", "/incidents", json={"title": "Manual case"}))["id"]


async def test_evidence_round_trip_and_tampering(incident, acme):
    api, inc = incident
    e = (await upload(api, inc, "../../päron.pdf")).json()
    assert e["original_filename"] == "päron.pdf"
    got = await api("GET", f"/evidence/{e['id']}/download")
    assert got.content == PDF and got.headers["content-type"] == "application/octet-stream"
    assert got.headers["content-disposition"].startswith("attachment")

    stored = [p for p in (get_settings().evidence_dir / str(acme.org_id)).iterdir()]
    assert len(stored) == 1 and "ron" not in stored[0].name  # stored under a random key
    stored[0].write_bytes(PDF + b"tampered")
    assert (await api.ok("POST", f"/evidence/{e['id']}/verify"))["verification_status"] == "mismatch"
    assert (await api("GET", f"/evidence/{e['id']}/download")).status_code == 409
    stored[0].unlink()
    assert (await api.ok("POST", f"/evidence/{e['id']}/verify"))["verification_status"] == "missing"


async def test_oversized_and_disguised_uploads_leave_nothing_behind(incident, acme, monkeypatch):
    api, inc = incident
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    assert (await upload(api, inc, data=PDF + b"0" * 1_100_000)).status_code == 413
    assert (await upload(api, inc, data=b"MZ not a pdf")).status_code == 422
    assert (await upload(api, inc, "page.html", b"<script>")).status_code == 415
    assert (await upload(api, inc, data=b"")).status_code == 422
    folder = get_settings().evidence_dir / str(acme.org_id)
    assert not folder.exists() or not list(folder.iterdir())
    assert (await api.ok("GET", "/evidence"))["total"] == 0


async def test_audit_chain_verifies_and_detects_edits(sign_in, acme, owner):
    api = await sign_in(acme)
    await asyncio.gather(*[api.ok("POST", "/incidents", json={"title": f"Case {i}"}) for i in range(6)])
    admin = await sign_in(acme, "org_admin")
    good = await admin.ok("GET", "/audit-logs/verify-chain")
    assert good["valid"] and good["checked"] >= 8
    # Only a superuser-level edit can change history; the chain still exposes it.
    async with owner() as db:
        await db.execute(text("SELECT set_config('app.current_org_id', :o, true)"), {"o": str(acme.org_id)})
        db.info["org_id"] = acme.org_id
        await db.execute(text("ALTER TABLE audit_logs DISABLE ROW LEVEL SECURITY"))
        await db.execute(text("UPDATE audit_logs SET details = '{\"priority\":\"low\"}' WHERE id = "
                              "(SELECT id FROM audit_logs WHERE action = 'incident.created' LIMIT 1)"))
        await db.execute(text("ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY"))
        await db.commit()
    bad = await admin.ok("GET", "/audit-logs/verify-chain")
    assert not bad["valid"] and bad["broken_at"]


async def test_app_role_cannot_rewrite_the_audit_log(sign_in, acme):
    await sign_in(acme)
    for sql in ("UPDATE audit_logs SET action = 'x'", "DELETE FROM audit_logs", "TRUNCATE audit_logs"):
        async with tenant_session(acme.org_id) as db:
            with pytest.raises(Exception, match="permission denied"):
                await db.execute(text(sql))

"""API keys: what they may do, who may manage them, and when they stop working."""

import re

from sqlalchemy import text

from app.core.config import get_settings
from app.core.logging import JsonFormatter
from app.main import app
from app.services import api_keys
from tests.conftest import Api
from tests.integration.test_ingestion import auth, txn

SENDS = {"/transactions", "/transactions/batch", "/transactions/beneficiaries", "/auth-events"}


async def make(admin, **kw):
    return await admin.ok("POST", "/organizations/api-keys", json={"name": "Core banking", "expires_in_days": 90} | kw)


async def test_a_key_sends_events_and_is_shown_once(http, sign_in, acme):
    admin = await sign_in(acme, "org_admin")
    created = await make(admin)
    system = Api(http, created["key"])
    assert (await system("POST", "/transactions", json=txn(acme))).status_code == 201
    assert (await system("POST", "/transactions", json=txn(acme))).status_code == 200  # still idempotent
    assert (await system("POST", "/transactions/batch", json={"events": [txn(acme, "t-2")]})).status_code == 200
    assert (await system("POST", "/auth-events", json=auth(acme, "a-1", 3))).status_code == 201
    assert (await admin.ok("GET", "/transactions"))["total"] == 2
    listed = (await admin.ok("GET", "/organizations/api-keys"))[0]
    assert "key" not in listed and "key_hash" not in listed
    assert listed["last4"] == created["key"][-4:] and listed["last_used_at"] and listed["last_used_ip"]
    actions = [r for r in (await admin.ok("GET", "/audit-logs"))["items"] if r["action"] == "api_key.created"]
    assert len(actions) == 1 and created["key"] not in str(actions)


async def test_a_key_opens_nothing_except_the_sending_routes(http, sign_in, acme):
    system = Api(http, (await make(await sign_in(acme, "org_admin")))["key"])
    checked = 0
    for path, ops in app.openapi()["paths"].items():
        short = path.removeprefix(get_settings().api_prefix)
        for method, op in ops.items():
            if not op.get("security") or (method == "post" and short in SENDS):
                continue
            r = await system(method.upper(), re.sub(r"{\w+}", "00000000-0000-0000-0000-000000000000", short))
            assert r.status_code == 401, f"{method} {short} -> {r.status_code}"
            checked += 1
    assert checked > 50


async def test_a_key_is_tied_to_its_organization(http, sign_in, acme, rival):
    admin = await sign_in(acme, "org_admin")
    key = (await make(admin))["key"]
    r = await Api(http, key)("POST", "/transactions", json=txn(rival))
    assert r.status_code == 422 and r.json()["error"]["code"] == "unknown_account"
    # Pointing a real secret at another organization does not work.
    forged = key.replace(acme.org_id.hex, rival.org_id.hex)
    assert (await Api(http, forged)("POST", "/transactions", json=txn(rival))).status_code == 401
    other = await sign_in(rival, "org_admin")
    assert await other.ok("GET", "/organizations/api-keys") == []
    key_id = (await admin.ok("GET", "/organizations/api-keys"))[0]["id"]
    assert (await other("DELETE", f"/organizations/api-keys/{key_id}")).status_code == 404


async def test_revoked_expired_and_invented_keys_are_refused(owner, http, sign_in, acme):
    admin = await sign_in(acme, "org_admin")
    revoked, expired = await make(admin), await make(admin, name="Old")
    await admin.ok("DELETE", f"/organizations/api-keys/{revoked['id']}")
    assert (await admin("DELETE", f"/organizations/api-keys/{revoked['id']}")).status_code == 404
    async with owner() as db:
        db.info["org_id"] = acme.org_id
        await db.execute(text("UPDATE api_keys SET expires_at = now() - interval '1 second' WHERE id = :i"),
                         {"i": expired["id"]})
        await db.commit()
    for key in (revoked["key"], expired["key"], f"fsk_{acme.org_id.hex}_{'A' * 43}", "fsk_", "fsk_x_y"):
        r = await Api(http, key)("POST", "/transactions", json=txn(acme))
        assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_api_key"


async def test_keys_keep_working_when_two_factor_is_required(owner, http, sign_in, acme):
    admin, analyst = await sign_in(acme, "org_admin"), await sign_in(acme, "soc_analyst")
    system = Api(http, (await make(admin))["key"])
    async with owner() as db:
        db.info["org_id"] = acme.org_id
        await db.execute(text("UPDATE organizations SET settings = settings || '{\"require_mfa\": true}'"))
        await db.commit()
    assert (await analyst("POST", "/transactions", json=txn(acme))).status_code == 403
    assert (await system("POST", "/transactions", json=txn(acme))).status_code == 201


async def test_people_without_the_permission_still_cannot_send(sign_in, acme):
    viewer = await sign_in(acme, "viewer")
    assert (await viewer("POST", "/transactions", json=txn(acme))).status_code == 403


async def test_the_number_of_keys_is_limited(sign_in, acme, monkeypatch):
    monkeypatch.setattr(api_keys, "MAX_KEYS", 2)
    admin = await sign_in(acme, "org_admin")
    first = await make(admin)
    await make(admin)
    body = {"name": "Third", "expires_in_days": None}
    assert (await admin("POST", "/organizations/api-keys", json=body)).status_code == 409
    await admin.ok("DELETE", f"/organizations/api-keys/{first['id']}")
    assert (await admin.ok("POST", "/organizations/api-keys", json=body))["expires_at"] is None


async def test_neither_the_database_nor_the_log_holds_the_key(owner, sign_in, acme):
    import logging

    key = (await make(await sign_in(acme, "org_admin")))["key"]
    async with owner() as db:
        db.info["org_id"] = acme.org_id
        assert key not in str((await db.execute(text("SELECT * FROM api_keys"))).all())
    record = logging.LogRecord("x", logging.INFO, "", 0, "header %s", (key,), None)
    assert key not in JsonFormatter().format(record)

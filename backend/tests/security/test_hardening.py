"""Regression tests for the findings in docs/security.md. Each one failed before its fix."""

import asyncio
import uuid

import pytest

from app.core import rate_limit
from app.core.config import Settings, get_settings
from app.core.redis import get_redis
from tests.conftest import PASSWORD
from tests.integration.test_cases import PDF, raise_alert, upload
from tests.integration.test_ingestion import txn

NEW = "Another-Horse-43"


@pytest.fixture
async def incident(sign_in, acme):
    api = await sign_in(acme)
    return api, (await api.ok("POST", f"/alerts/{await raise_alert(api, acme)}/escalate", json={}))["id"]


# -- F-01: uploads are read before the caller is known, and without a size limit -----------------
def _stream(chunks: int, sent: list[int]):
    async def body():
        yield (b'--b\r\nContent-Disposition: form-data; name="file"; filename="a.txt"\r\n'
               b"Content-Type: text/plain\r\n\r\n")
        for _ in range(chunks):
            sent.append(1)
            yield b"x" * 65536
        yield b"\r\n--b--\r\n"

    return body()


async def test_an_anonymous_upload_is_refused_without_reading_it(anon):
    sent: list[int] = []
    r = await anon("POST", "/evidence", content=_stream(200, sent),
                   headers={"Content-Type": "multipart/form-data; boundary=b"})
    assert r.status_code == 401 and len(sent) < 5


async def test_an_oversized_upload_stops_being_read_at_the_limit(incident, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    sent: list[int] = []
    r = await incident[0]("POST", "/evidence", content=_stream(400, sent),  # 25 MB, no Content-Length
                          headers={"Content-Type": "multipart/form-data; boundary=b"})
    assert r.status_code == 413 and r.json()["error"]["code"] == "body_too_large" and len(sent) < 60


async def test_a_large_json_body_is_refused(anon):
    r = await anon("POST", "/auth/login", content=b'{"email":"' + b"a" * 3_000_000 + b'"}',
                   headers={"Content-Type": "application/json"})
    assert r.status_code == 413


async def test_upload_still_validates_its_fields(incident):
    api, incident_id = incident
    assert (await api("POST", "/evidence", data={"incident_id": incident_id})).status_code == 422
    assert (await api("POST", "/evidence", data={"incident_id": "nope"}, files={"file": ("a.pdf", PDF)})).status_code == 422
    assert (await upload(api, incident_id)).status_code == 201


# -- F-02: the timeline shows evidence to roles that may not read evidence -----------------------
async def test_the_timeline_hides_evidence_from_a_viewer(incident, sign_in, acme):
    api, incident_id = incident
    assert (await upload(api, incident_id, name="salary-dispute.pdf")).status_code == 201
    viewer = await sign_in(acme, "viewer")
    seen = await viewer("GET", f"/incidents/{incident_id}/timeline")
    assert seen.status_code == 200 and "Incident opened" in seen.text
    assert "salary-dispute" not in seen.text and "vidence" not in seen.text
    assert "salary-dispute" in (await api("GET", f"/incidents/{incident_id}/timeline")).text


# -- F-03: signing out a session leaves its access token working ---------------------------------
async def test_revoking_a_session_stops_its_access_token_at_once(http, sign_in, acme):
    stolen = await sign_in(acme)
    stolen_id = next(s["id"] for s in await stolen.ok("GET", "/auth/sessions") if s["current"])
    http.cookies.clear()
    mine = await sign_in(acme)
    assert (await mine("DELETE", f"/auth/sessions/{stolen_id}")).status_code == 204
    assert (await stolen("GET", "/auth/me")).status_code == 401
    assert (await mine("GET", "/auth/me")).status_code == 200


async def test_a_password_change_stops_other_access_tokens_at_once(http, sign_in, acme):
    other = await sign_in(acme)  # issued within the same second as the change
    mine = await sign_in(acme)
    r = await mine("POST", "/auth/change-password", json={"current_password": PASSWORD, "new_password": NEW})
    assert r.status_code == 200
    assert (await other("GET", "/auth/me")).status_code == 401
    mine.token = r.json()["access_token"]
    assert (await mine("GET", "/auth/me")).status_code == 200


# -- F-04: a stolen token can guess the current password without limit ---------------------------
async def test_guessing_the_current_password_is_locked_and_audited(http, sign_in, acme):
    api = await sign_in(acme)
    guess = {"current_password": "wrong", "new_password": NEW}
    codes = [(await api("POST", "/auth/change-password", json=guess)).status_code for _ in range(7)]
    assert codes[:5] == [400] * 5 and codes[5:] == [429] * 2
    right = await api("POST", "/auth/change-password", json={"current_password": PASSWORD, "new_password": NEW})
    assert right.status_code == 429  # locked, even with the right password
    await sign_in(acme)  # the lock must not let a thief block the owner's sign-in
    log = await (await sign_in(acme, "org_admin")).ok("GET", "/audit-logs?category=auth")
    assert sum(e["action"] == "auth.password_change_failed" for e in log["items"]) == 5


# -- F-05: a refused or high-risk payment makes the attacker's device look familiar --------------
def _attack(tenant, event_id, minutes_ago, **kw):
    return txn(tenant, event_id, minutes_ago, device_id="evil", ip_address="100.64.3.3", **kw)


async def test_a_failed_payment_never_makes_a_device_trusted(sign_in, acme):
    api = await sign_in(acme)
    await api.ok("POST", "/transactions", json=_attack(acme, "probe", 3 * 1440, amount="10", status="failed"))
    later = await api.ok("POST", "/transactions", json=_attack(acme, "later", 10, amount="100"))
    assert later["risk_score"] >= 15  # still an unrecognised device and network


async def test_a_high_risk_payment_never_makes_a_device_trusted(sign_in, acme):
    api = await sign_in(acme)
    ben = await api.ok("POST", "/transactions/beneficiaries", json={
        "external_event_id": "b1", "account_ref": acme.account_ref, "name": "Mule", "bank_name": "Bank",
        "ifsc": "HDFC0001234", "account_number_last4": "4321",
        "occurred_at": txn(acme, "t", 3 * 1440 + 5)["occurred_at"]})
    big = await api.ok("POST", "/transactions", json=_attack(
        acme, "big", 3 * 1440, amount="800000", beneficiary_id=ben["id"]))
    assert big["risk_level"] in ("HIGH", "CRITICAL")
    later = await api.ok("POST", "/transactions", json=_attack(acme, "later", 10, amount="100"))
    assert later["risk_score"] >= 15


# -- F-06: counters can lose their expiry --------------------------------------------------------
async def test_counters_always_carry_an_expiry():
    r, key = get_redis(), str(uuid.uuid4())
    await r.set(f"fail:{key}", 1)  # as left behind by a crash between INCR and EXPIRE
    await rate_limit.begin_attempt(key, 5, 15, "locked")
    assert await r.ttl(f"fail:{key}") > 0


async def test_parallel_guesses_cannot_outrun_the_lockout(http, acme):
    body = {"email": acme.email("viewer"), "password": "wrong"}
    codes = [r.status_code for r in await asyncio.gather(
        *(http.post("/api/v1/auth/login", json=body) for _ in range(15)))]
    assert codes.count(401) <= 5 and codes.count(429) >= 10


# -- F-07: a wildcard CORS origin was accepted together with credentials --------------------------
def test_a_wildcard_cors_origin_is_refused():
    with pytest.raises(ValueError, match="exact origins"):
        Settings(cors_origins=["*"])


def test_demo_mode_is_as_strict_as_production_except_for_redis():
    ok = {"env": "demo", "jwt_secret": "x" * 40, "encryption_key": "y" * 40, "redis_url": "memory://",
          "cookie_secure": True}
    s = Settings(_env_file=None, **ok)
    assert s.is_public and not s.mail_available and not s.registration_available
    for bad in ({"jwt_secret": "short"}, {"encryption_key": None}, {"cookie_secure": False}):
        with pytest.raises(ValueError):
            Settings(_env_file=None, **ok | bad)
    with pytest.raises(ValueError, match="Redis"):
        Settings(_env_file=None, **ok | {"env": "production"})

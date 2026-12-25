from datetime import UTC, datetime

import pytest

from app.core.config import Settings
from app.core.errors import AppError
from app.core.permissions import ROLE_PERMISSIONS, P
from app.core.security import validate_password_strength
from app.reports.csv_export import render
from app.services.evidence import detect_mime, safe_filename
from app.simulator.runner import simulated_start
from app.simulator.scenarios import SCENARIOS, generate

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40


@pytest.mark.parametrize("scenario", [s.code for s in SCENARIOS])
def test_scenarios_are_repeatable(scenario):
    a, b = (generate(scenario, "MCB-1", 7, 500_000, "same") for _ in range(2))
    assert a == b and a
    if scenario == "normal_activity":
        assert generate(scenario, "MCB-1", 8, None, "same") != a


def test_simulated_ips_are_never_public():
    import ipaddress

    shared = ipaddress.ip_network("100.64.0.0/10")
    for s in SCENARIOS:
        for seed in range(20):
            for e in generate(s.code, f"A-{seed}", seed, None, str(seed)):
                if ip := e.data.get("ip_address"):
                    addr = ipaddress.ip_address(ip)
                    assert addr.is_private or addr in shared


@pytest.mark.parametrize("hour", range(24))
def test_simulated_clock_is_always_in_the_past(hour):
    now = datetime(2026, 3, 9, hour, 5, tzinfo=UTC)
    for s in SCENARIOS:
        start = simulated_start(s.code, 9000, "Asia/Kolkata", now)
        assert start.hour == s.start_hour
        assert 9000 <= (now - start).total_seconds() < 86400 + 9000


def test_csv_neutralises_formulas():
    out = render(["a"], [["=HYPERLINK(1)"], ["@x"], ["+1"], ["-1"], ["  =1"], ["safe"], [5]]).decode("utf-8-sig")
    assert out.splitlines() == ["a", "'=HYPERLINK(1)", "'@x", "'+1", "'-1", "'  =1", "safe", "5"]


@pytest.mark.parametrize(("given", "want"), [("../../etc/passwd.txt", "passwd.txt"), ("C:\\x\\shot.png", "shot.png"),
                                             ("a\r\nb.txt", "ab.txt"), ("evil\u202egnp.txt", "evilgnp.txt")])
def test_filenames_are_sanitised(given, want):
    assert safe_filename(given) == want


@pytest.mark.parametrize(("name", "head"), [("x.png", b"MZ\x90\x00"), ("x.pdf", PNG), ("x.txt", PNG),
                                            ("x.txt", b"a\x00b"), ("x.html", b"<script>"), ("x.exe", b"MZ"),
                                            ("x.svg", b"<svg>")])
def test_mismatched_or_unsafe_files_are_refused(name, head):
    with pytest.raises(AppError):
        detect_mime(name, head)


def test_matching_files_are_accepted():
    assert detect_mime("a.png", PNG) == "image/png"
    assert detect_mime("a.csv", b"a,b\n1,2") == "text/csv"


@pytest.mark.parametrize("bad", ["short", "alllowercaseletters", "password123", "1234567890123"])
def test_weak_passwords(bad):
    with pytest.raises(ValueError):
        validate_password_strength(bad)


@pytest.mark.parametrize("override", [{"jwt_secret": "change-me"}, {"redis_url": "memory://"},
                                      {"cookie_secure": False}, {"encryption_key": None},
                                      {"encryption_key": "x" * 40}, {"smtp_host": "m", "smtp_security": "none"},
                                      {"smtp_host": "m", "public_url": "http://f.example"}])
def test_production_refuses_insecure_configuration(override):
    good = {"env": "production", "jwt_secret": "x" * 40, "redis_url": "redis://r:6379/0", "cookie_secure": True,
            "encryption_key": "y" * 40, "public_url": "https://f.example"}
    Settings(_env_file=None, **good)
    with pytest.raises(ValueError):
        Settings(_env_file=None, **(good | override))


def test_role_matrix():
    assert ROLE_PERMISSIONS["org_admin"] == set(P)
    assert P.USERS_MANAGE not in ROLE_PERMISSIONS["security_manager"]
    for role in ("auditor", "viewer"):
        writes = {p for p in ROLE_PERMISSIONS[role] if p.value.split(":")[1] in ("write", "manage", "run", "ingest")}
        assert not writes
    assert P.AUDIT_READ not in ROLE_PERMISSIONS["soc_analyst"]

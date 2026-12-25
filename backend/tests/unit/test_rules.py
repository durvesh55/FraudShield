"""Each rule: fires at its boundary, stays quiet just below it."""

from datetime import UTC, datetime

import pytest

from app.detection.context import Baseline, EventContext
from app.detection.rules.catalog import SPECS, format_money

BASE = Baseline(avg_amount=5000, daily_value=10_000, active_start=8, active_end=21, sample_size=50)


def ctx(**kw) -> EventContext:
    values = {"kind": "transaction", "occurred_at": datetime(2026, 1, 5, 12, tzinfo=UTC), "local_hour": 12,
              "baseline": BASE} | kw
    return EventContext(**values)


def run(code: str, **kw):
    spec = SPECS[code]
    return spec.evaluate(ctx(**kw), spec.defaults())


@pytest.mark.parametrize(("code", "fires", "quiet"), [
    ("FS-001", {"amount": 200_000}, {"amount": 24_999}),
    ("FS-001", {"amount": 40_000}, {"amount": 39_999}),  # 8x the account average
    ("FS-002", {"txn_count": {10: 5}}, {"txn_count": {10: 4}}),
    ("FS-003", {"amount": 50_000, "beneficiary_age_hours": 24}, {"amount": 50_000, "beneficiary_age_hours": 24.1}),
    ("FS-003", {"amount": 50_000, "beneficiary_age_hours": 1}, {"amount": 49_999, "beneficiary_age_hours": 1}),
    ("FS-004", {"is_auth_failure": True, "failed_auth": {15: 4}}, {"is_auth_failure": True, "failed_auth": {15: 3}}),
    ("FS-004", {"is_auth_failure": True, "failed_auth": {15: 9}}, {"is_auth_failure": False, "failed_auth": {15: 9}}),
    ("FS-005", {"is_new_device": True}, {}),
    ("FS-005", {"is_new_ip": True}, {}),
    ("FS-006", {"local_hour": 4}, {"local_hour": 8}),
    ("FS-006", {"local_hour": 22}, {"local_hour": 21}),
    ("FS-007", {"beneficiaries_added": {60: 3}}, {"beneficiaries_added": {60: 2}}),
    ("FS-008", {"value_sum": {24: 80_000}}, {"value_sum": {24: 79_999}}),
    ("FS-009", {"failed_auth": {60: 3}, "amount": 10_000}, {"failed_auth": {60: 2}, "amount": 10_000}),
    ("FS-009", {"failed_auth": {60: 3}, "amount": 10_000}, {"failed_auth": {60: 3}, "amount": 9_999}),
    ("FS-010", {"hours_since_password_reset": 24, "amount": 25_000},
     {"hours_since_password_reset": 24.1, "amount": 25_000}),
])
def test_rule_boundaries(code, fires, quiet):
    strength, explanation, _ = run(code, **fires)
    assert 0 < strength <= 1
    assert explanation
    assert run(code, **quiet) is None


def test_night_activity_is_normal_for_a_night_customer():
    night = Baseline(avg_amount=5000, daily_value=10_000, active_start=0, active_end=23, sample_size=50)
    assert run("FS-006", baseline=night, local_hour=3) is None


def test_rules_that_need_a_baseline_stay_quiet_without_one():
    empty = Baseline()
    assert run("FS-008", baseline=empty, value_sum={24: 10**7}) is None
    assert run("FS-001", baseline=empty, amount=150_000) is None
    assert run("FS-006", baseline=empty, local_hour=12) is None


def test_every_rule_is_present():
    assert list(SPECS) == [f"FS-{i:03d}" for i in range(1, 11)]


@pytest.mark.parametrize(("amount", "text"), [(800_000, "INR 8,00,000"), (999, "INR 999"), (1000, "INR 1,000"),
                                              (12_345_678, "INR 1,23,45,678")])
def test_indian_digit_grouping(amount, text):
    assert format_money(amount) == text

import random
from datetime import UTC, datetime

import pytest

from app.detection.context import Baseline, EventContext, RuleConfig
from app.detection.rules.catalog import CATALOG
from app.detection.scoring import DEFAULT_WEIGHTS, classify, evaluate

RULES = [RuleConfig(s.code, s.factor, s.applies_to, True, {}) for s in CATALOG]
BASE = Baseline(avg_amount=5000, daily_value=10_000, active_start=8, active_end=21, sample_size=50)


def attack(**kw) -> EventContext:
    values = dict(
        kind="transaction", occurred_at=datetime(2026, 1, 5, tzinfo=UTC), local_hour=2, baseline=BASE,
        amount=800_000, txn_count={10: 12}, value_sum={24: 900_000}, beneficiary_age_hours=0.1,
        beneficiaries_added={60: 6}, is_new_device=True, is_new_ip=True, failed_auth={15: 6, 60: 6},
        hours_since_password_reset=0.2)
    return EventContext(**(values | kw))


def test_default_weights_match_the_specification():
    assert DEFAULT_WEIGHTS == {
        "unusual_amount": 20, "new_beneficiary": 15, "unusual_device": 15, "authentication_anomaly": 15,
        "transaction_frequency": 15, "unusual_timing": 10, "behavioural_deviation": 10}
    assert sum(DEFAULT_WEIGHTS.values()) == 100


@pytest.mark.parametrize(("score", "level"), [(0, "LOW"), (29, "LOW"), (30, "MEDIUM"), (59, "MEDIUM"),
                                              (60, "HIGH"), (79, "HIGH"), (80, "CRITICAL"), (100, "CRITICAL")])
def test_level_boundaries(score, level):
    assert classify(score) == level


def test_everything_at_once_is_exactly_100():
    assert evaluate(attack(), RULES, DEFAULT_WEIGHTS).score == 100


def test_correlated_rules_count_once():
    """FS-009 and FS-010 share a factor, as do FS-003 and FS-007."""
    r = evaluate(attack(), RULES, DEFAULT_WEIGHTS)
    fired = {h.code for h in r.hits}
    assert {"FS-009", "FS-010", "FS-003", "FS-007"} <= fired
    assert r.contributions["authentication_anomaly"] == 15
    assert r.contributions["new_beneficiary"] == 15
    for factor in ("authentication_anomaly", "new_beneficiary"):
        assert sum(1 for h in r.hits if h.factor == factor and h.contribution > 0) == 1


def test_score_is_explained_by_its_contributions():
    rng = random.Random(1)
    for _ in range(500):
        c = attack(amount=rng.uniform(1, 10**6), local_hour=rng.randrange(24), txn_count={10: rng.randrange(1, 15)},
                   beneficiary_age_hours=rng.uniform(0, 50), is_new_device=rng.random() < 0.5,
                   is_new_ip=rng.random() < 0.5, failed_auth={15: 0, 60: rng.randrange(6)},
                   value_sum={24: rng.uniform(1, 10**6)})
        r = evaluate(c, RULES, DEFAULT_WEIGHTS)
        assert 0 <= r.score <= 100
        assert abs(r.score - sum(h.contribution for h in r.hits)) <= 0.51
        assert all(r.contributions[f] <= DEFAULT_WEIGHTS[f] for f in r.contributions)


def test_disabled_rules_and_wrong_event_kinds_do_not_fire():
    off = [RuleConfig(r.code, r.factor, r.applies_to, False, {}) for r in RULES]
    assert evaluate(attack(), off, DEFAULT_WEIGHTS).score == 0
    fired = {h.code for h in evaluate(attack(kind="auth_event", is_auth_failure=True), RULES, DEFAULT_WEIGHTS).hits}
    assert fired == {"FS-004", "FS-005", "FS-006"}


def test_weights_and_thresholds_are_configurable():
    weights = DEFAULT_WEIGHTS | {"unusual_amount": 0, "unusual_device": 35}
    r = evaluate(attack(), RULES, weights)
    assert r.contributions["unusual_amount"] == 0
    assert r.contributions["unusual_device"] == 35
    strict = [RuleConfig("FS-002", "transaction_frequency", "transaction", True, {"count": 50})]
    assert evaluate(attack(), strict, DEFAULT_WEIGHTS).hits == []

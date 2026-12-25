"""Turns rule hits into one explainable 0-100 score.

Rules that describe the same underlying signal share a factor. Only the strongest hit in a factor
counts, so correlated rules cannot inflate the total. The score is an indicator for triage; it is
NOT a calibrated probability of fraud.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.detection.context import EventContext, Hit, RuleConfig
from app.detection.rules.catalog import SPECS

ENGINE_VERSION = "1.0.0"

DEFAULT_WEIGHTS: dict[str, int] = {
    "unusual_amount": 20, "new_beneficiary": 15, "unusual_device": 15, "authentication_anomaly": 15,
    "transaction_frequency": 15, "unusual_timing": 10, "behavioural_deviation": 10,
}
FACTOR_LABELS = {
    "unusual_amount": "Unusual amount", "new_beneficiary": "New beneficiary",
    "unusual_device": "Unusual IP/device", "authentication_anomaly": "Authentication anomaly",
    "transaction_frequency": "Transaction frequency", "unusual_timing": "Unusual timing",
    "behavioural_deviation": "Behavioural deviation",
}
LEVELS = ("LOW", "MEDIUM", "HIGH", "CRITICAL")


def classify(score: int) -> str:
    if score >= 80:
        return "CRITICAL"
    if score >= 60:
        return "HIGH"
    return "MEDIUM" if score >= 30 else "LOW"


@dataclass(slots=True)
class Assessment:
    score: int
    level: str
    contributions: dict[str, float]
    hits: list[Hit]
    alert_always: bool


def evaluate(ctx: EventContext, rules: list[RuleConfig], weights: dict[str, int]) -> Assessment:
    hits: list[Hit] = []
    always = False
    for rule in rules:
        if not rule.enabled or rule.applies_to not in ("both", ctx.kind):
            continue
        spec = SPECS[rule.code]
        thresholds = spec.defaults() | rule.thresholds
        result = spec.evaluate(ctx, thresholds)
        if result is None:
            continue
        strength, explanation, details = result
        hits.append(Hit(rule.code, rule.factor, round(min(1.0, max(0.0, strength)), 3), explanation, details))
        always = always or bool(thresholds["alert_always"])

    contributions: dict[str, float] = {}
    strongest: dict[str, Hit] = {}
    for hit in hits:
        if hit.factor not in strongest or hit.strength > strongest[hit.factor].strength:
            strongest[hit.factor] = hit
    for factor, hit in strongest.items():
        hit.contribution = round(weights.get(factor, 0) * hit.strength, 2)
        contributions[factor] = hit.contribution
    score = max(0, min(100, int(sum(contributions.values()) + 0.5)))
    return Assessment(score, classify(score), contributions, hits, always)

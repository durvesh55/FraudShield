"""Model features. Built from the same EventContext the rules use, so training and serving agree."""

from __future__ import annotations

import math
from typing import Any

from app.detection.context import EventContext

FEATURE_NAMES = [
    "log_amount", "amount_vs_average", "value_24h_vs_usual", "transactions_60m", "beneficiary_age_log_hours",
    "beneficiaries_added_24h", "failed_auth_60m", "is_new_device", "is_new_ip", "hour_sin", "hour_cos",
    "recent_password_reset",
]
# Windows every context must provide in addition to those configured on rules.
MINUTE_WINDOWS = {60, 1440}
HOUR_WINDOWS = {24}


def build_features(c: EventContext) -> dict[str, float]:
    b = c.baseline
    age = c.beneficiary_age_hours if c.beneficiary_age_hours is not None else 24 * 365
    angle = 2 * math.pi * c.local_hour / 24
    reset = c.hours_since_password_reset
    out = {
        "log_amount": math.log1p(c.amount),
        "amount_vs_average": min(c.amount / b.avg_amount, 100.0) if b.avg_amount else 1.0,
        "value_24h_vs_usual": min(c.value_sum.get(24, 0.0) / b.daily_value, 100.0) if b.daily_value else 1.0,
        "transactions_60m": float(c.txn_count.get(60, 1)),
        "beneficiary_age_log_hours": math.log1p(min(max(age, 0.0), 24 * 365)),
        "beneficiaries_added_24h": float(c.beneficiaries_added.get(1440, 0)),
        "failed_auth_60m": float(c.failed_auth.get(60, 0)),
        "is_new_device": float(c.is_new_device),
        "is_new_ip": float(c.is_new_ip),
        "hour_sin": math.sin(angle), "hour_cos": math.cos(angle),
        "recent_password_reset": 1.0 if reset is not None and reset <= 24 else 0.0,
    }
    return {k: round(v, 5) for k, v in out.items()}


def vector(features: dict[str, Any], names: list[str]) -> list[float]:
    return [float(features.get(n, 0.0)) for n in names]

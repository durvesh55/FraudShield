"""Plain-data inputs and outputs of the detection engine. Nothing here touches the database."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(slots=True)
class Baseline:
    """What is normal for one account, computed from its own history."""

    avg_amount: float = 0.0
    p95_amount: float = 0.0
    daily_value: float = 0.0
    active_start: int = 7
    active_end: int = 22
    sample_size: int = 0

    @classmethod
    def from_json(cls, data: dict[str, Any] | None) -> Baseline:
        known = {k: v for k, v in (data or {}).items() if k in cls.__slots__}
        return cls(**known)


@dataclass(slots=True)
class EventContext:
    kind: str  # "transaction" | "auth_event"
    occurred_at: datetime
    local_hour: int
    baseline: Baseline
    # transaction facts
    amount: float = 0.0
    currency: str = "INR"
    txn_count: dict[int, int] = field(default_factory=dict)  # window minutes -> count, incl. this event
    value_sum: dict[int, float] = field(default_factory=dict)  # window hours -> value, incl. this event
    beneficiary_age_hours: float | None = None
    beneficiaries_added: dict[int, int] = field(default_factory=dict)  # window minutes -> additions
    # access facts
    is_new_device: bool = False
    is_new_ip: bool = False
    device_id: str | None = None
    ip_address: str | None = None
    failed_auth: dict[int, int] = field(default_factory=dict)  # window minutes -> failures (login + OTP)
    is_auth_failure: bool = False
    hours_since_password_reset: float | None = None


@dataclass(slots=True)
class Hit:
    code: str
    factor: str
    strength: float
    explanation: str
    details: dict[str, Any] = field(default_factory=dict)
    contribution: float = 0.0


@dataclass(slots=True)
class RuleConfig:
    code: str
    factor: str
    applies_to: str
    enabled: bool
    thresholds: dict[str, Any]

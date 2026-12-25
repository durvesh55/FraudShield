"""The ten built-in detection rules.

Each rule is a pure function `(EventContext, thresholds) -> (strength, explanation, details) | None`.
Strength is 0-1 and is multiplied by the weight of the rule's factor (see scoring.py).
Defaults below are copied into every organization's `detection_rules`, where they can be tuned.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.detection.context import EventContext

Result = tuple[float, str, dict[str, Any]] | None
RuleFn = Callable[[EventContext, dict[str, Any]], Result]


@dataclass(frozen=True, slots=True)
class Threshold:
    key: str
    label: str
    default: float
    minimum: float
    maximum: float
    unit: str = ""


@dataclass(frozen=True, slots=True)
class RuleSpec:
    code: str
    name: str
    description: str
    factor: str
    applies_to: str
    thresholds: tuple[Threshold, ...]
    alert_always: bool
    evaluate: RuleFn

    def defaults(self) -> dict[str, Any]:
        return {t.key: t.default for t in self.thresholds} | {"alert_always": self.alert_always}


def format_money(amount: float, currency: str = "INR") -> str:
    """12345678 -> 'INR 1,23,45,678' (Indian digit grouping for INR)."""
    whole = f"{amount:,.0f}"
    if currency == "INR":
        digits = f"{amount:.0f}"
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join([*groups, tail])
    return f"{currency} {whole}"


def _minutes(value: float) -> str:
    return f"{value:g} minutes"


def _high_value(c: EventContext, t: dict[str, Any]) -> Result:
    absolute, multiple = t["absolute_amount"], t["baseline_multiplier"]
    best: Result = None
    if c.amount >= absolute:
        strength = 0.6 + 0.4 * min(1.0, (c.amount / absolute - 1) / 2)
        best = (strength, f"Amount {format_money(c.amount, c.currency)} is at or above the "
                          f"{format_money(absolute, c.currency)} threshold", {"threshold": absolute})
    avg = c.baseline.avg_amount
    if avg > 0 and c.amount >= t["min_amount"] and c.amount >= multiple * avg:
        ratio = c.amount / avg
        strength = 0.5 + 0.5 * min(1.0, (ratio / multiple - 1) / 2)
        if best is None or strength > best[0]:
            best = (strength, f"Amount {format_money(c.amount, c.currency)} is {ratio:.1f}x this account's "
                              f"average of {format_money(avg, c.currency)}", {"ratio": round(ratio, 2)})
    return best


def _burst(c: EventContext, t: dict[str, Any]) -> Result:
    n = c.txn_count.get(int(t["window_minutes"]), 0)
    if n < t["count"]:
        return None
    return (min(1.0, 0.6 + 0.4 * (n - t["count"]) / t["count"]),
            f"{n} transactions within {_minutes(t['window_minutes'])} (threshold {t['count']:g})", {"count": n})


def _new_beneficiary(c: EventContext, t: dict[str, Any]) -> Result:
    age = c.beneficiary_age_hours
    if age is None or age > t["max_age_hours"] or c.amount < t["min_amount"]:
        return None
    ago = f"{age * 60:.0f} minutes" if age < 2 else f"{age:.0f} hours"
    return (1.0 if age <= t["max_age_hours"] / 4 else 0.7,
            f"{format_money(c.amount, c.currency)} sent to a beneficiary added {ago} earlier",
            {"beneficiary_age_hours": round(age, 2)})


def _failed_auth(c: EventContext, t: dict[str, Any]) -> Result:
    n = c.failed_auth.get(int(t["window_minutes"]), 0)
    if not c.is_auth_failure or n < t["failures"]:
        return None
    return (min(1.0, 0.7 + 0.1 * (n - t["failures"])),
            f"{n} failed authentication attempts within {_minutes(t['window_minutes'])}", {"failures": n})


def _new_device(c: EventContext, t: dict[str, Any]) -> Result:
    if not (c.is_new_device or c.is_new_ip):
        return None
    what = "device and network" if c.is_new_device and c.is_new_ip else (
        "device" if c.is_new_device else "network")
    strength = {"device and network": 1.0, "device": 0.8, "network": 0.4}[what]
    return (strength, f"Unrecognised {what} for this account (first seen less than "
                      f"{t['trust_after_hours']:g} hours ago)",
            {"device_id": c.device_id, "ip_address": c.ip_address})


def _unusual_time(c: EventContext, t: dict[str, Any]) -> Result:
    start, end, h = int(t["quiet_start_hour"]), int(t["quiet_end_hour"]), c.local_hour
    b = c.baseline
    if b.sample_size and b.active_start <= h <= b.active_end:
        return None  # normal for this customer, even at night
    quiet = start <= h < end if start <= end else (h >= start or h < end)
    if quiet:
        return 1.0, f"Activity at {h:02d}:00-{h:02d}:59 falls in quiet hours ({start:02d}:00-{end:02d}:00)", {
            "local_hour": h}
    if b.sample_size:
        return 0.5, (f"Activity at {h:02d}:00-{h:02d}:59 is outside this account's usual hours "
                     f"({b.active_start:02d}:00-{b.active_end:02d}:59)"), {"local_hour": h}
    return None


def _many_beneficiaries(c: EventContext, t: dict[str, Any]) -> Result:
    n = c.beneficiaries_added.get(int(t["window_minutes"]), 0)
    if n < t["count"]:
        return None
    return (min(1.0, 0.7 + 0.1 * (n - t["count"])),
            f"{n} beneficiaries added within {_minutes(t['window_minutes'])}", {"count": n})


def _velocity(c: EventContext, t: dict[str, Any]) -> Result:
    total, usual = c.value_sum.get(int(t["window_hours"]), 0.0), c.baseline.daily_value
    if usual <= 0 or total < t["min_total"]:
        return None
    ratio = total / (usual * t["window_hours"] / 24)
    if ratio < t["multiplier"]:
        return None
    return (min(1.0, 0.5 + 0.5 * (ratio / t["multiplier"] - 1)),
            f"{format_money(total, c.currency)} moved in {t['window_hours']:g} hours, {ratio:.1f}x this account's "
            "usual rate", {"ratio": round(ratio, 2)})


def _anomaly_then_transfer(c: EventContext, t: dict[str, Any]) -> Result:
    n = c.failed_auth.get(int(t["window_minutes"]), 0)
    if n < t["failures"] or c.amount < t["min_amount"]:
        return None
    return (1.0, f"Transfer followed {n} failed authentication attempts in the previous "
                 f"{_minutes(t['window_minutes'])}", {"failures": n})


def _after_reset(c: EventContext, t: dict[str, Any]) -> Result:
    h = c.hours_since_password_reset
    if h is None or h > t["window_hours"] or c.amount < t["min_amount"]:
        return None
    ago = f"{h * 60:.0f} minutes" if h < 2 else f"{h:.0f} hours"
    return (1.0 if h <= 2 else 0.6,
            f"Transfer of {format_money(c.amount, c.currency)} made {ago} after a password reset",
            {"hours_since_reset": round(h, 2)})


def _window(default: float) -> Threshold:
    return Threshold("window_minutes", "Time window", default, 1, 1440, "minutes")


def _amount(key: str, label: str, default: float) -> Threshold:
    return Threshold(key, label, default, 0, 1_000_000_000, "currency")


CATALOG: tuple[RuleSpec, ...] = (
    RuleSpec("FS-001", "High-value transaction",
             "Amount exceeds a fixed threshold or is far above the account's own average.",
             "unusual_amount", "transaction",
             (_amount("absolute_amount", "Amount threshold", 200_000),
              Threshold("baseline_multiplier", "Multiple of account average", 8, 1.5, 100, "x"),
              _amount("min_amount", "Ignore amounts below", 25_000)), False, _high_value),
    RuleSpec("FS-002", "Transaction burst", "Many transactions from one account in a short period.",
             "transaction_frequency", "transaction",
             (Threshold("count", "Transactions", 5, 2, 100), _window(10)), True, _burst),
    RuleSpec("FS-003", "Large transfer to new beneficiary",
             "A recently added beneficiary receives a large transfer.", "new_beneficiary", "transaction",
             (Threshold("max_age_hours", "Beneficiary newer than", 24, 1, 720, "hours"),
              _amount("min_amount", "Minimum amount", 50_000)), True, _new_beneficiary),
    RuleSpec("FS-004", "Repeated failed authentication",
             "Several failed logins or OTP checks on one account.", "authentication_anomaly", "auth_event",
             (Threshold("failures", "Failed attempts", 4, 2, 50), _window(15)), True, _failed_auth),
    RuleSpec("FS-005", "Unrecognised device or network",
             "Activity from a device or IP range not previously associated with the account.",
             "unusual_device", "both",
             (Threshold("trust_after_hours", "Trust a device after", 24, 1, 720, "hours"),), False, _new_device),
    RuleSpec("FS-006", "Unusual activity time",
             "Activity in quiet hours or outside the account's usual hours.", "unusual_timing", "both",
             (Threshold("quiet_start_hour", "Quiet hours start", 0, 0, 23, "hour"),
              Threshold("quiet_end_hour", "Quiet hours end", 5, 0, 23, "hour")), False, _unusual_time),
    RuleSpec("FS-007", "Multiple beneficiary additions",
             "Several beneficiaries added shortly before a transfer.", "new_beneficiary", "transaction",
             (Threshold("count", "Beneficiaries", 3, 2, 50), _window(60)), True, _many_beneficiaries),
    RuleSpec("FS-008", "Unusual transaction velocity",
             "Total value moved is far above the account's usual rate.", "behavioural_deviation", "transaction",
             (Threshold("window_hours", "Time window", 24, 1, 168, "hours"),
              Threshold("multiplier", "Multiple of usual rate", 8, 1.5, 100, "x"),
              _amount("min_total", "Ignore totals below", 50_000)), False, _velocity),
    RuleSpec("FS-009", "Transfer after authentication anomaly",
             "A transfer shortly after repeated failed logins or OTP checks.", "authentication_anomaly",
             "transaction",
             (Threshold("failures", "Failed attempts", 3, 1, 50), _window(60),
              _amount("min_amount", "Minimum amount", 10_000)), True, _anomaly_then_transfer),
    RuleSpec("FS-010", "Transfer after password reset",
             "A significant transfer soon after the account's password was reset.", "authentication_anomaly",
             "transaction",
             (Threshold("window_hours", "Time since reset", 24, 1, 168, "hours"),
              _amount("min_amount", "Minimum amount", 25_000)), False, _after_reset),
)
SPECS: dict[str, RuleSpec] = {r.code: r for r in CATALOG}

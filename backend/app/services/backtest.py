"""Replays past events through the rule engine twice, with today's settings and with a proposed change.

Nothing is stored. Both sides use the same replay, so differences come from the change alone. The
facts for each event are rebuilt from stored rows as they stood at the event's own time.
"""

from __future__ import annotations

import asyncio
import uuid
from bisect import bisect_left, bisect_right
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import accumulate
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Principal
from app.core.errors import AppError, NotFound
from app.db.base import utcnow
from app.detection import scoring
from app.detection.context import Baseline, EventContext, RuleConfig
from app.detection.rules.catalog import SPECS
from app.models import AccountDevice, AuthEvent, BankAccount, Beneficiary, RiskAssessment, Transaction
from app.repositories.analytics import SYNTHETIC_NOTE, confusion
from app.repositories.facts import ip_prefix, windows
from app.services.detection_config import merge_thresholds, rule_configs, weights_of
from app.services.ingestion import ALERT_MERGE_GAP, BASELINE_MAX_AGE, DEFAULT_ALERT_THRESHOLD

MAX_EVENTS = 50_000  # also bounds the devices and payees read with them
MAX_RUNNING = 2  # replays at once across all organizations: they share the API process
HISTORY = timedelta(days=90)  # what the behavioural baseline looks back on
SHOWN_CHANGES = 20
_running: set[uuid.UUID] = set()  # one replay per organization at a time


@dataclass(slots=True)
class Settings:
    rules: list[RuleConfig]
    weights: dict[str, int]
    threshold: int

    @property
    def trust_hours(self) -> float:
        return next((float((SPECS["FS-005"].defaults() | r.thresholds)["trust_after_hours"])
                     for r in self.rules if r.code == "FS-005"), 24.0)


@dataclass(slots=True)
class Txn:
    id: uuid.UUID
    at: datetime
    amount: float
    currency: str
    device: str | None
    ip: str | None
    beneficiary_added: datetime | None
    label: str | None
    score: int | None
    level: str | None


@dataclass(slots=True)
class Auth:
    id: uuid.UUID
    at: datetime
    kind: str
    outcome: str
    device: str | None
    ip: str | None
    score: int | None

    @property
    def failed(self) -> bool:
        return self.outcome == "failure" and self.kind in ("login", "otp_verification")


@dataclass(slots=True)
class History:
    holder: str
    txns: list[Txn] = field(default_factory=list)
    auths: list[Auth] = field(default_factory=list)
    added: list[datetime] = field(default_factory=list)
    seen: dict[tuple[str, str], datetime] = field(default_factory=dict)
    earliest: dict[str, datetime] = field(default_factory=dict)  # first sighting of any value, per kind

    def see(self, kind: str, value: str, first: datetime) -> None:
        self.seen[kind, value] = first
        self.earliest[kind] = min(first, self.earliest.get(kind, first))


def _in_window(times: list[datetime], now: datetime, span: timedelta) -> int:
    return bisect_right(times, now) - bisect_right(times, now - span)


def _baseline(h: History, times: list[datetime], now: datetime, zone: ZoneInfo) -> Baseline | None:
    """Same summary as facts.compute_baseline, from rows already in memory."""
    rows = [t for t in h.txns[bisect_right(times, now - HISTORY):bisect_left(times, now)]
            if t.level in (None, "LOW", "MEDIUM")]
    if len(rows) < 10:
        return None
    amounts, hours = np.array([t.amount for t in rows]), np.array([t.at.astimezone(zone).hour for t in rows])
    days = max(1.0, (now - rows[0].at).total_seconds() / 86400)
    return Baseline(round(float(amounts.mean()), 2), round(float(np.percentile(amounts, 95)), 2),
                    round(float(amounts.sum() / days), 2), int(np.percentile(hours, 2)),
                    int(np.percentile(hours, 98)), len(rows))


def _contexts(h: History, start: datetime, zone: ZoneInfo, sizes: dict[str, set[int]]
              ) -> Iterable[tuple[EventContext, Txn | Auth]]:
    t_times, a_times = [t.at for t in h.txns], [a.at for a in h.auths]
    f_times = [a.at for a in h.auths if a.failed]
    resets = [a.at for a in h.auths if a.kind == "password_reset" and a.outcome == "success"]
    totals = [0.0, *accumulate(t.amount for t in h.txns)]
    events: list[Txn | Auth] = sorted([*h.txns[bisect_left(t_times, start):], *h.auths[bisect_left(a_times, start):]],
                                      key=lambda e: e.at)
    baseline, computed = Baseline(), None
    for e in events:
        now = e.at
        if computed is None or now - computed > BASELINE_MAX_AGE:
            if fresh := _baseline(h, t_times, now, zone):
                baseline, computed = fresh, now
        ctx = EventContext(
            kind="transaction" if isinstance(e, Txn) else "auth_event", occurred_at=now, baseline=baseline,
            local_hour=now.astimezone(zone).hour, device_id=e.device, ip_address=e.ip,
            failed_auth={m: _in_window(f_times, now, timedelta(minutes=m)) for m in sizes["failed"]})
        if isinstance(e, Auth):
            ctx.is_auth_failure = e.failed
        else:
            end = bisect_right(t_times, now)
            ctx.amount, ctx.currency = e.amount, e.currency
            ctx.txn_count = {m: _in_window(t_times, now, timedelta(minutes=m)) for m in sizes["count"]}
            ctx.value_sum = {x: totals[end] - totals[bisect_right(t_times, now - timedelta(hours=x))]
                             for x in sizes["value"]}
            ctx.beneficiaries_added = {m: _in_window(h.added, now, timedelta(minutes=m)) for m in sizes["added"]}
            if e.beneficiary_added:
                ctx.beneficiary_age_hours = (now - e.beneficiary_added).total_seconds() / 3600
            if n := bisect_right(resets, now):
                ctx.hours_since_password_reset = (now - resets[n - 1]).total_seconds() / 3600
        yield ctx, e


def _access(h: History, ctx: EventContext, trust_hours: float) -> tuple[bool, bool]:
    """Was the device or network new at the time? Mirrors facts.observe_access."""
    cutoff = ctx.occurred_at - timedelta(hours=trust_hours)
    flags = []
    for kind, value in (("device", ctx.device_id), ("ip_prefix", ip_prefix(ctx.ip_address))):
        known = kind in h.earliest and h.earliest[kind] < ctx.occurred_at
        first = h.seen.get((kind, value)) if value else None
        flags.append(bool(value) and known and (first is None or first > cutoff))
    return flags[0], flags[1]


class Tally:
    def __init__(self) -> None:
        self.levels = dict.fromkeys(scoring.LEVELS, 0)
        self.flagged = self.alerts = 0
        self.truth = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
        self.last: dict[int, datetime] = {}

    def add(self, account: int, at: datetime, result: scoring.Assessment, threshold: int, label: str | None,
            is_txn: bool) -> bool:
        flag = result.score >= threshold or result.alert_always
        if is_txn:
            self.levels[result.level] += 1
            if label:
                self.truth[("t" if flag == (label == "fraud") else "f") + ("p" if flag else "n")] += 1
        if flag:
            self.flagged += 1
            # Alerts on one account merge while events keep coming, as they do live.
            if account not in self.last or at - self.last[account] > ALERT_MERGE_GAP:
                self.alerts += 1
            self.last[account] = at
        return flag

    def out(self, days: float) -> dict[str, Any]:
        return {"alerts": self.alerts, "alerts_per_day": round(self.alerts / days, 1), "flagged_events": self.flagged,
                "levels": self.levels, "performance": confusion(**self.truth)}


def replay(accounts: list[History], start: datetime, end: datetime, zone: ZoneInfo, now: Settings,
           then: Settings) -> dict[str, Any]:
    both = [*now.rules, *then.rules]
    sizes = {"count": windows(both, {"FS-002"}, "window_minutes", set()),
             "value": windows(both, {"FS-008"}, "window_hours", set()),
             "added": windows(both, {"FS-007"}, "window_minutes", set()),
             "failed": windows(both, {"FS-004", "FS-009"}, "window_minutes", set())}
    before, after = Tally(), Tally()
    changes: list[dict[str, Any]] = []
    transactions = events = recorded = matching = 0
    for n, h in enumerate(accounts):
        for ctx, e in _contexts(h, start, zone, sizes):
            is_txn, label = isinstance(e, Txn), getattr(e, "label", None)
            events, transactions = events + 1, transactions + is_txn
            ctx.is_new_device, ctx.is_new_ip = _access(h, ctx, now.trust_hours)
            old = scoring.evaluate(ctx, now.rules, now.weights)
            if then.trust_hours != now.trust_hours:
                ctx.is_new_device, ctx.is_new_ip = _access(h, ctx, then.trust_hours)
            new = scoring.evaluate(ctx, then.rules, then.weights)
            was = before.add(n, e.at, old, now.threshold, label, is_txn)
            will = after.add(n, e.at, new, then.threshold, label, is_txn)
            if e.score is not None:
                recorded, matching = recorded + 1, matching + (e.score == old.score)
            if is_txn and was != will:
                changes.append({"transaction_id": e.id, "holder_name": h.holder, "amount": f"{e.amount:.2f}",
                                "currency": e.currency, "occurred_at": e.at, "score_before": old.score,
                                "score_after": new.score, "level_after": new.level,
                                "now_flagged": will, "known_outcome": label})
    days = (end - start).total_seconds() / 86400
    changes.sort(key=lambda c: (-abs(c["score_after"] - c["score_before"]), -c["occurred_at"].timestamp()))
    return {"range": {"from": start, "to": end}, "events": events, "transactions": transactions,
            "labelled": sum(before.truth.values()), "note": SYNTHETIC_NOTE,
            "current": before.out(days), "proposed": after.out(days),
            "newly_flagged": sum(c["now_flagged"] for c in changes),
            "no_longer_flagged": sum(not c["now_flagged"] for c in changes), "changes": changes[:SHOWN_CHANGES],
            "matches_recorded": round(matching / recorded, 4) if recorded else None}


def _too_large() -> AppError:
    return AppError("There is too much activity to replay. Choose a shorter period", code="range_too_large",
                    status_code=422)


async def _load(db: AsyncSession, start: datetime, end: datetime) -> list[History]:
    accounts = {i: History(name) for i, name in await db.execute(select(BankAccount.id, BankAccount.holder_name))}
    since = start - HISTORY

    def between(model):
        return and_(model.occurred_at > since, model.occurred_at <= end)

    txns = (await db.execute(
        select(Transaction.account_id, Transaction.id, Transaction.occurred_at, Transaction.amount,
               Transaction.currency, Transaction.device_id, Transaction.ip_address, Beneficiary.added_at,
               Transaction.sim_label, RiskAssessment.total_score, RiskAssessment.level)
        .outerjoin(Beneficiary, Beneficiary.id == Transaction.beneficiary_id)
        .outerjoin(RiskAssessment, and_(RiskAssessment.subject_type == "transaction",
                                        RiskAssessment.subject_id == Transaction.id))
        .where(between(Transaction)).order_by(Transaction.occurred_at).limit(MAX_EVENTS + 1))).all()
    auths = (await db.execute(
        select(AuthEvent.account_id, AuthEvent.id, AuthEvent.occurred_at, AuthEvent.event_type, AuthEvent.outcome,
               AuthEvent.device_id, AuthEvent.ip_address, RiskAssessment.total_score)
        .outerjoin(RiskAssessment, and_(RiskAssessment.subject_type == "auth_event",
                                        RiskAssessment.subject_id == AuthEvent.id))
        .where(between(AuthEvent)).order_by(AuthEvent.occurred_at).limit(MAX_EVENTS + 1))).all()
    if len(txns) + len(auths) > MAX_EVENTS:
        raise _too_large()
    payees = (await db.execute(select(Beneficiary.account_id, Beneficiary.added_at).where(
        Beneficiary.added_at > since).order_by(Beneficiary.added_at).limit(MAX_EVENTS + 1))).all()
    devices = (await db.execute(select(AccountDevice.account_id, AccountDevice.kind, AccountDevice.value,
                                       AccountDevice.first_seen).limit(MAX_EVENTS + 1))).all()
    if len(payees) + len(devices) > MAX_EVENTS:
        raise _too_large()
    for account, i, at, amount, *rest in txns:
        accounts[account].txns.append(Txn(i, at, float(amount), *rest))
    for account, *rest in auths:
        accounts[account].auths.append(Auth(*rest))
    for account, at in payees:
        accounts[account].added.append(at)
    for account, *seen in devices:
        accounts[account].see(*seen)
    return [h for h in accounts.values() if h.txns or h.auths]


async def run(db: AsyncSession, who: Principal, *, days: int, changes: dict[str, dict[str, Any]],
              weights: dict[str, int] | None, threshold: int | None) -> dict[str, Any]:
    rules = await rule_configs(db)
    if unknown := set(changes) - {r.code for r in rules}:
        raise NotFound(f"Detection rule {min(unknown)} not found")
    current = Settings(rules, weights_of(who.organization),
                       int(who.organization.settings.get("alert_threshold", DEFAULT_ALERT_THRESHOLD)))
    proposed = Settings([_changed(r, changes[r.code]) if r.code in changes else r for r in rules],
                        weights or current.weights, threshold or current.threshold)
    if who.org_id in _running:
        raise AppError("A test is already running for this organization. Try again in a moment",
                       code="backtest_running", status_code=409)
    if len(_running) >= MAX_RUNNING:
        raise AppError("Other tests are running. Try again in a moment", code="backtest_running", status_code=409)
    _running.add(who.org_id)
    try:
        end = utcnow()
        start = end - timedelta(days=days)
        history = await _load(db, start, end)
        return await asyncio.to_thread(replay, history, start, end, ZoneInfo(who.organization.timezone), current,
                                       proposed)
    finally:
        _running.discard(who.org_id)


def _changed(r: RuleConfig, change: dict[str, Any]) -> RuleConfig:
    enabled = change.get("enabled")
    return RuleConfig(r.code, r.factor, r.applies_to, r.enabled if enabled is None else enabled,
                      merge_thresholds(r.code, r.thresholds, change.get("thresholds"), change.get("alert_always")))

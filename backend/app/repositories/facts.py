"""Collects the historical facts the detection engine needs for one event."""

from __future__ import annotations

import ipaddress
import uuid
from collections.abc import Iterable
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.detection.context import Baseline, RuleConfig
from app.detection.rules.catalog import SPECS
from app.ml.features import HOUR_WINDOWS, MINUTE_WINDOWS
from app.models import AccountDevice, AuthEvent, Beneficiary, RiskAssessment, Transaction


def ip_prefix(ip: str | None) -> str | None:
    """Group addresses by network: /24 for IPv4, /48 for IPv6."""
    if not ip:
        return None
    addr = ipaddress.ip_address(ip)
    return str(ipaddress.ip_network(f"{addr}/{24 if addr.version == 4 else 48}", strict=False))


def windows(rules: Iterable[RuleConfig], codes: set[str], key: str, extra: set[int]) -> set[int]:
    configured = {int((SPECS[r.code].defaults() | r.thresholds)[key]) for r in rules if r.code in codes}
    return configured | extra


async def _windowed(db: AsyncSession, column, base, now: datetime, spans: dict[int, timedelta], agg) -> dict:
    """One query, one FILTERed aggregate per window (window start exclusive, `now` inclusive)."""
    keys = sorted(spans)
    row = (await db.execute(
        select(*[agg().filter(column > now - spans[k]) for k in keys])
        .where(base, column <= now, column > now - max(spans.values())))).one()
    return dict(zip(keys, row, strict=True))


async def txn_counts(db: AsyncSession, account_id: uuid.UUID, now: datetime, rules: list[RuleConfig]):
    mins = windows(rules, {"FS-002"}, "window_minutes", MINUTE_WINDOWS)
    return await _windowed(db, Transaction.occurred_at, Transaction.account_id == account_id, now,
                           {m: timedelta(minutes=m) for m in mins}, func.count)


async def value_sums(db: AsyncSession, account_id: uuid.UUID, now: datetime, rules: list[RuleConfig]):
    hours = windows(rules, {"FS-008"}, "window_hours", HOUR_WINDOWS)
    raw = await _windowed(db, Transaction.occurred_at, Transaction.account_id == account_id, now,
                          {h: timedelta(hours=h) for h in hours}, lambda: func.sum(Transaction.amount))
    return {k: float(v or 0) for k, v in raw.items()}


async def beneficiary_additions(db: AsyncSession, account_id: uuid.UUID, now: datetime, rules: list[RuleConfig]):
    mins = windows(rules, {"FS-007"}, "window_minutes", MINUTE_WINDOWS)
    return await _windowed(db, Beneficiary.added_at, Beneficiary.account_id == account_id, now,
                           {m: timedelta(minutes=m) for m in mins}, func.count)


async def failed_auth_counts(db: AsyncSession, account_id: uuid.UUID, now: datetime, rules: list[RuleConfig]):
    mins = windows(rules, {"FS-004", "FS-009"}, "window_minutes", MINUTE_WINDOWS)
    failed = and_(AuthEvent.account_id == account_id, AuthEvent.outcome == "failure",
                  AuthEvent.event_type.in_(("login", "otp_verification")))
    return await _windowed(db, AuthEvent.occurred_at, failed, now,
                           {m: timedelta(minutes=m) for m in mins}, func.count)


async def hours_since_reset(db: AsyncSession, account_id: uuid.UUID, now: datetime) -> float | None:
    at = await db.scalar(select(func.max(AuthEvent.occurred_at)).where(
        AuthEvent.account_id == account_id, AuthEvent.event_type == "password_reset",
        AuthEvent.outcome == "success", AuthEvent.occurred_at <= now))
    return (now - at).total_seconds() / 3600 if at else None


async def observe_access(db: AsyncSession, *, org_id: uuid.UUID, account_id: uuid.UUID, device_id: str | None,
                         ip: str | None, now: datetime, trust_after_hours: float, learn: bool,
                         run_id: uuid.UUID | None) -> tuple[bool, bool]:
    """Return (is_new_device, is_new_ip) and, when `learn`, remember what was seen.

    A device counts as new until `trust_after_hours` have passed since it first appeared, so an
    intruder's login does not immediately legitimise the transfer that follows it.
    """
    prefix = ip_prefix(ip)
    wanted = {"device": device_id, "ip_prefix": prefix}
    rows = (await db.scalars(select(AccountDevice).where(
        AccountDevice.account_id == account_id,
        or_(*[and_(AccountDevice.kind == k, AccountDevice.value == v) for k, v in wanted.items() if v])
        if any(wanted.values()) else AccountDevice.id.is_(None)))).all()
    known_kinds = set(await db.scalars(select(AccountDevice.kind).where(
        AccountDevice.account_id == account_id).distinct()))
    cutoff = now - timedelta(hours=trust_after_hours)
    found = {r.kind: r for r in rows}

    flags = {}
    for kind, value in wanted.items():
        seen = found.get(kind)
        # With no history of this kind at all there is nothing to compare against.
        flags[kind] = bool(value) and kind in known_kinds and (seen is None or seen.first_seen > cutoff)
        if value and learn:
            # The very first device ever seen becomes the baseline and is trusted from the start.
            first = now if kind in known_kinds else now - timedelta(days=3650)
            await db.execute(insert(AccountDevice).values(
                id=uuid.uuid4(), organization_id=org_id, account_id=account_id, kind=kind, value=value,
                first_seen=first, last_seen=now, simulation_run_id=run_id)
                .on_conflict_do_update(constraint="uq_account_devices_value",
                                       set_={"last_seen": func.greatest(AccountDevice.last_seen, now)}))
    return flags["device"], flags["ip_prefix"]


async def compute_baseline(db: AsyncSession, account_id: uuid.UUID, now: datetime, tz: str) -> Baseline | None:
    """Summarise the last 90 days, leaving out activity already judged HIGH or CRITICAL."""
    rows = (await db.execute(
        select(Transaction.amount, Transaction.occurred_at)
        .outerjoin(RiskAssessment, and_(RiskAssessment.subject_type == "transaction",
                                        RiskAssessment.subject_id == Transaction.id))
        .where(Transaction.account_id == account_id, Transaction.occurred_at <= now,
               Transaction.occurred_at > now - timedelta(days=90),
               or_(RiskAssessment.level.is_(None), RiskAssessment.level.in_(("LOW", "MEDIUM")))))).all()
    if len(rows) < 10:
        return None
    amounts = np.array([float(a) for a, _ in rows])
    zone = ZoneInfo(tz)
    hours = np.array([t.astimezone(zone).hour for _, t in rows])
    days = max(1.0, (now - min(t for _, t in rows)).total_seconds() / 86400)
    return Baseline(avg_amount=round(float(amounts.mean()), 2),
                    p95_amount=round(float(np.percentile(amounts, 95)), 2),
                    daily_value=round(float(amounts.sum() / days), 2),
                    active_start=int(np.percentile(hours, 2)), active_end=int(np.percentile(hours, 98)),
                    sample_size=len(rows))

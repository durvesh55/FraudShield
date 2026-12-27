"""Dashboard and detection analytics. Every number is computed from stored rows."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, case, distinct, func, literal, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from app.detection.rules.catalog import SPECS
from app.detection.scoring import LEVELS
from app.models import (
    Alert,
    AlertEvent,
    AuditLog,
    AuthEvent,
    BankAccount,
    Incident,
    ModelVersion,
    RiskAssessment,
    RuleHit,
    Transaction,
)

SYNTHETIC_NOTE = ("Measured on simulator events with known labels. These figures describe behaviour on "
                  "synthetic data, not real-world fraud detection accuracy.")


def ratio(a: int, b: int) -> float | None:
    return round(a / b, 4) if b else None


def confusion(tp: int, fp: int, fn: int, tn: int) -> dict[str, Any]:
    p, r = ratio(tp, tp + fp), ratio(tp, tp + fn)
    f1 = round(2 * p * r / (p + r), 4) if p and r else (0.0 if p is not None and r is not None else None)
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": p, "recall": r, "f1": f1,
            "false_positive_rate": ratio(fp, fp + tn)}


def _between(col, a: datetime, b: datetime):
    return and_(col >= a, col < b)


async def _kpis(db: AsyncSession, a: datetime, b: datetime) -> dict[str, Any]:
    t = (await db.execute(
        select(func.count(), func.coalesce(func.sum(Transaction.amount), 0),
               func.count().filter(RiskAssessment.total_score >= 30))
        .select_from(Transaction).outerjoin(RiskAssessment, RiskAssessment.subject_id == Transaction.id)
        .where(_between(Transaction.occurred_at, a, b)))).one()
    critical = await db.scalar(select(func.count()).select_from(Alert).where(
        Alert.severity == "CRITICAL", _between(Alert.last_seen_at, a, b)))
    return {"transactions": t[0], "value": float(t[1]), "suspicious": t[2], "critical_alerts": critical or 0}


async def rules_performance(db: AsyncSession, a: datetime, b: datetime) -> dict[str, Any]:
    """Alerted vs. simulator ground truth, per transaction."""
    flagged = select(AlertEvent.subject_id).where(AlertEvent.subject_type == "transaction")
    hit = Transaction.id.in_(flagged)
    fraud = Transaction.sim_label == "fraud"
    row = (await db.execute(select(
        func.count().filter(hit, fraud), func.count().filter(hit, ~fraud),
        func.count().filter(~hit, fraud), func.count().filter(~hit, ~fraud))
        .where(Transaction.sim_label.is_not(None), _between(Transaction.occurred_at, a, b)))).one()
    return confusion(*row) | {"labelled": sum(row), "note": SYNTHETIC_NOTE}


async def analyst_outcomes(db: AsyncSession, a: datetime, b: datetime) -> dict[str, Any]:
    rows = dict((await db.execute(select(Alert.resolution, func.count()).where(
        Alert.status == "resolved", _between(Alert.last_seen_at, a, b)).group_by(Alert.resolution))).all())
    tp, fp = rows.get("true_positive", 0), rows.get("false_positive", 0) + rows.get("benign", 0)
    return {"resolved": sum(rows.values()), "by_resolution": rows, "confirmed_rate": ratio(tp, tp + fp)}


async def top_rules(db: AsyncSession, a: datetime, b: datetime, limit: int = 10) -> list[dict[str, Any]]:
    occurred = func.coalesce(Transaction.occurred_at, AuthEvent.occurred_at)
    rows = await db.execute(
        select(RuleHit.rule_code, func.count().label("n"), func.avg(RuleHit.contribution))
        .join(RiskAssessment, RiskAssessment.id == RuleHit.assessment_id)
        .outerjoin(Transaction, Transaction.id == RiskAssessment.subject_id)
        .outerjoin(AuthEvent, AuthEvent.id == RiskAssessment.subject_id)
        .where(_between(occurred, a, b)).group_by(RuleHit.rule_code)
        .order_by(func.count().desc(), RuleHit.rule_code).limit(limit))
    return [{"code": c, "name": SPECS[c].name, "hits": n, "avg_contribution": round(float(avg), 1)}
            for c, n, avg in rows]


async def _levels(db: AsyncSession, a: datetime, b: datetime) -> list[dict[str, Any]]:
    rows = dict((await db.execute(
        select(RiskAssessment.level, func.count()).join(Transaction, Transaction.id == RiskAssessment.subject_id)
        .where(_between(Transaction.occurred_at, a, b)).group_by(RiskAssessment.level))).all())
    return [{"level": x, "count": rows.get(x, 0)} for x in LEVELS]


async def _by_hour(db: AsyncSession, a: datetime, b: datetime, tz: str) -> list[dict[str, Any]]:
    """Scored transactions per weekday (1 is Monday) and local hour; quiet hours are left out."""
    local = func.timezone(tz, Transaction.occurred_at)
    day, hour = func.extract("isodow", local).label("day"), func.extract("hour", local).label("hour")
    rows = await db.execute(
        select(day, hour, *[func.count().filter(RiskAssessment.level == x) for x in LEVELS])
        .join(RiskAssessment, RiskAssessment.subject_id == Transaction.id)
        .where(_between(Transaction.occurred_at, a, b)).group_by(day, hour).order_by(day, hour))
    return [{"weekday": int(d), "hour": int(h), **dict(zip(LEVELS, n, strict=True))} for d, h, *n in rows]


def _buckets(a: datetime, b: datetime) -> str:
    return "hour" if b - a <= timedelta(days=2) else "day"


async def _trend(db: AsyncSession, a: datetime, b: datetime, tz: str) -> list[dict[str, Any]]:
    """Gap-free series: buckets come from generate_series, so quiet periods show as zero."""
    unit = _buckets(a, b)
    step = timedelta(hours=1) if unit == "hour" else timedelta(days=1)
    slots = select(func.generate_series(
        func.date_trunc(unit, func.timezone(tz, a)), func.timezone(tz, b - timedelta(microseconds=1)), step)
        .label("t")).subquery()
    bucket = func.date_trunc(unit, func.timezone(tz, Transaction.occurred_at)).label("t")
    data = (select(bucket, func.count().label("n"), func.sum(Transaction.amount).label("v"),
                   func.count().filter(RiskAssessment.total_score >= 30).label("f"))
            .outerjoin(RiskAssessment, RiskAssessment.subject_id == Transaction.id)
            .where(_between(Transaction.occurred_at, a, b)).group_by(bucket).subquery())
    rows = await db.execute(select(slots.c.t, data.c.n, data.c.v, data.c.f)
                            .outerjoin(data, data.c.t == slots.c.t).order_by(slots.c.t))
    return [{"bucket": t.isoformat(), "transactions": n or 0, "value": float(v or 0), "flagged": f or 0}
            for t, n, v, f in rows]


async def recent_security_events(db: AsyncSession, limit: int = 8) -> list[dict[str, Any]]:
    txn = select(literal("transaction").label("kind"), Transaction.id.label("id"),
                 Transaction.txn_type.label("what"), Transaction.status.label("outcome"),
                 Transaction.account_id, Transaction.occurred_at, Transaction.is_simulated)
    auth = select(literal("auth_event"), AuthEvent.id, AuthEvent.event_type, AuthEvent.outcome,
                  AuthEvent.account_id, AuthEvent.occurred_at, AuthEvent.is_simulated)
    ev = union_all(txn, auth).subquery()
    rows = await db.execute(
        select(ev, BankAccount.holder_name, RiskAssessment.total_score, RiskAssessment.level)
        .join(BankAccount, BankAccount.id == ev.c.account_id)
        .join(RiskAssessment, RiskAssessment.subject_id == ev.c.id)
        .where(RiskAssessment.total_score >= 15).order_by(ev.c.occurred_at.desc()).limit(limit))
    return [{"kind": r.kind, "id": str(r.id), "what": r.what, "outcome": r.outcome,
             "holder_name": r.holder_name, "occurred_at": r.occurred_at, "is_simulated": r.is_simulated,
             "risk_score": r.total_score, "risk_level": r.level} for r in rows]


async def recent_activity(db: AsyncSession, limit: int = 8) -> list[dict[str, Any]]:
    prefixes = ("alert.", "incident.", "evidence.", "rule.", "weights.", "report.", "simulator.", "model.")
    rows = await db.scalars(select(AuditLog).where(
        AuditLog.actor_id.is_not(None),
        case((func.split_part(AuditLog.action, ".", 1).in_([p[:-1] for p in prefixes]), True), else_=False))
        .order_by(AuditLog.seq.desc()).limit(limit))
    return [{"id": str(r.id), "actor": r.actor_email, "action": r.action, "target_type": r.target_type,
             "target_id": r.target_id, "reference": r.details.get("reference"), "created_at": r.created_at}
            for r in rows]


async def dashboard(db: AsyncSession, a: datetime, b: datetime, tz: str) -> dict[str, Any]:
    active_model = await db.scalar(select(ModelVersion).where(
        ModelVersion.is_active.is_(True), ModelVersion.algorithm == "isolation_forest"))
    return {
        "range": {"from": a, "to": b, "bucket": _buckets(a, b), "timezone": tz},
        "kpis": await _kpis(db, a, b),
        "previous": await _kpis(db, a - (b - a), a),
        "open_incidents": await db.scalar(select(func.count()).select_from(Incident).where(
            Incident.status.not_in(("resolved", "closed")))) or 0,
        "open_alerts": await db.scalar(select(func.count()).select_from(Alert).where(
            Alert.status != "resolved")) or 0,
        "risk_distribution": await _levels(db, a, b),
        "activity_by_hour": await _by_hour(db, a, b, tz),
        "trend": await _trend(db, a, b, tz),
        "top_rules": await top_rules(db, a, b, 6),
        "recent_events": await recent_security_events(db),
        "recent_activity": await recent_activity(db),
        "performance": {"rules": await rules_performance(db, a, b), "analyst": await analyst_outcomes(db, a, b),
                        "model": ({"algorithm": active_model.algorithm, "version": active_model.version,
                                   "metrics": active_model.metrics} if active_model else None)},
    }


async def detection(db: AsyncSession, a: datetime, b: datetime, tz: str) -> dict[str, Any]:
    """Data for the Detection Analytics page."""
    unit = _buckets(a, b)
    bucket = func.date_trunc(unit, func.timezone(tz, Alert.last_seen_at)).label("t")
    alert_rows = (await db.execute(select(bucket, Alert.severity, func.count()).where(
        _between(Alert.last_seen_at, a, b)).group_by(bucket, Alert.severity).order_by(bucket))).all()
    trend: dict[str, dict[str, Any]] = {}
    for t, sev, n in alert_rows:
        trend.setdefault(t.isoformat(), {"bucket": t.isoformat(), **dict.fromkeys(LEVELS, 0)})[sev] = n

    width = func.width_bucket(RiskAssessment.total_score, 0, 100, 10)
    hist = dict((await db.execute(
        select(width, func.count()).join(Transaction, Transaction.id == RiskAssessment.subject_id)
        .where(_between(Transaction.occurred_at, a, b)).group_by(width))).all())
    histogram = [{"range": f"{i * 10}-{i * 10 + 9 if i < 9 else 100}",
                  "count": hist.get(i + 1, 0) + (hist.get(11, 0) if i == 9 else 0)} for i in range(10)]

    # False positives per rule: which rules fire on events later judged legitimate.
    fp_rows = await db.execute(
        select(RuleHit.rule_code, func.count(distinct(RiskAssessment.id)).filter(Transaction.sim_label == "normal"),
               func.count(distinct(RiskAssessment.id)))
        .join(RiskAssessment, RiskAssessment.id == RuleHit.assessment_id)
        .join(Transaction, Transaction.id == RiskAssessment.subject_id)
        .where(Transaction.sim_label.is_not(None), _between(Transaction.occurred_at, a, b))
        .group_by(RuleHit.rule_code).order_by(RuleHit.rule_code))
    scenario = await db.execute(
        select(Transaction.scenario, func.count(), func.max(RiskAssessment.total_score),
               func.avg(RiskAssessment.total_score))
        .join(RiskAssessment, RiskAssessment.subject_id == Transaction.id)
        .where(Transaction.scenario.is_not(None), _between(Transaction.occurred_at, a, b))
        .group_by(Transaction.scenario).order_by(func.max(RiskAssessment.total_score).desc()))
    return {
        "range": {"from": a, "to": b, "bucket": unit, "timezone": tz},
        "top_rules": await top_rules(db, a, b), "alert_trend": list(trend.values()),
        "score_histogram": histogram, "rules_performance": await rules_performance(db, a, b),
        "analyst": await analyst_outcomes(db, a, b),
        "rule_false_positives": [{"code": c, "name": SPECS[c].name, "on_normal": fp, "total": n,
                                  "share": ratio(fp, n)} for c, fp, n in fp_rows],
        "scenarios": [{"scenario": s, "transactions": n, "max_score": m, "avg_score": round(float(av), 1)}
                      for s, n, m, av in scenario],
        "note": SYNTHETIC_NOTE,
    }


async def authentication(db: AsyncSession, a: datetime, b: datetime, tz: str) -> dict[str, Any]:
    unit = _buckets(a, b)
    step = timedelta(hours=1) if unit == "hour" else timedelta(days=1)
    in_range = _between(AuthEvent.occurred_at, a, b)

    def n(kind: str, outcome: str):
        return func.count().filter(AuthEvent.event_type == kind, AuthEvent.outcome == outcome)

    totals = (await db.execute(select(
        n("login", "success"), n("login", "failure"), n("otp_verification", "success"),
        n("otp_verification", "failure"), func.count().filter(AuthEvent.event_type == "password_reset"),
        func.count().filter(AuthEvent.event_type == "device_change")).where(in_range))).one()
    slots = select(func.generate_series(func.date_trunc(unit, func.timezone(tz, a)),
                                        func.timezone(tz, b - timedelta(microseconds=1)), step).label("t")).subquery()
    bucket = func.date_trunc(unit, func.timezone(tz, AuthEvent.occurred_at)).label("t")
    data = (select(bucket, n("login", "success").label("ok"), n("login", "failure").label("bad"),
                   n("otp_verification", "failure").label("otp"))
            .where(in_range).group_by(bucket).subquery())
    trend = await db.execute(select(slots.c.t, data.c.ok, data.c.bad, data.c.otp)
                             .outerjoin(data, data.c.t == slots.c.t).order_by(slots.c.t))
    new_access = await db.scalar(
        select(func.count(distinct(AuthEvent.id))).join(RiskAssessment, RiskAssessment.subject_id == AuthEvent.id)
        .join(RuleHit, RuleHit.assessment_id == RiskAssessment.id).where(in_range, RuleHit.rule_code == "FS-005"))
    hour = func.extract("hour", func.timezone(tz, AuthEvent.occurred_at))
    pattern = dict((await db.execute(select(hour, func.count()).where(
        in_range, AuthEvent.event_type == "login").group_by(hour))).all())
    keys = ("login_success", "login_failure", "otp_success", "otp_failure", "password_resets", "device_changes")
    return {
        "range": {"from": a, "to": b, "bucket": unit, "timezone": tz},
        "totals": dict(zip(keys, totals, strict=True)) | {"unrecognised_access": new_access or 0},
        "trend": [{"bucket": t.isoformat(), "success": x or 0, "failure": y or 0, "otp_failure": z or 0}
                  for t, x, y, z in trend],
        "hourly_logins": [{"hour": h, "count": int(pattern.get(h, 0))} for h in range(24)],
    }


async def suspicious_sessions(db: AsyncSession, a: datetime, b: datetime, limit: int) -> list[dict[str, Any]]:
    """Auth activity grouped by account + device + IP, where something looked wrong."""
    fails = func.count().filter(AuthEvent.outcome == "failure")
    top = func.max(RiskAssessment.total_score)
    rows = await db.execute(
        select(BankAccount.id, BankAccount.holder_name, BankAccount.account_ref, AuthEvent.device_id,
               AuthEvent.ip_address, func.max(AuthEvent.location_city), func.count(), fails,
               func.bool_or(and_(AuthEvent.event_type == "login", AuthEvent.outcome == "success")), top,
               func.min(AuthEvent.occurred_at), func.max(AuthEvent.occurred_at),
               func.bool_or(AuthEvent.is_simulated))
        .join(BankAccount, BankAccount.id == AuthEvent.account_id)
        .join(RiskAssessment, RiskAssessment.subject_id == AuthEvent.id)
        .where(_between(AuthEvent.occurred_at, a, b))
        .group_by(BankAccount.id, BankAccount.holder_name, BankAccount.account_ref, AuthEvent.device_id,
                  AuthEvent.ip_address)
        .having((top >= 15) | (fails >= 3)).order_by(top.desc(), func.max(AuthEvent.occurred_at).desc())
        .limit(limit))
    keys = ("account_id", "holder_name", "account_ref", "device_id", "ip_address", "location_city", "events",
            "failures", "signed_in", "max_score", "first_seen", "last_seen", "is_simulated")
    return [dict(zip(keys, r, strict=True)) for r in rows]

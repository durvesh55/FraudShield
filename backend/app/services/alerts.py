"""Alert queue: listing, assignment, status, resolution, escalation."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Select, String, cast, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Page, Principal
from app.core.errors import AppError, Conflict, NotFound
from app.db.base import utcnow
from app.models import (
    Alert,
    AlertEvent,
    AuthEvent,
    BankAccount,
    Incident,
    IncidentAlert,
    RiskAssessment,
    Transaction,
    User,
    UserRole,
)
from app.repositories import events as ev
from app.repositories.listing import like, ordering, paginate
from app.schemas.cases import AlertDetail, AlertRow, IncidentBrief, LinkedEvent
from app.schemas.common import UserRef
from app.services import audit


@dataclass(slots=True)
class AlertFilter:
    q: str | None = None
    status: list[str] | None = None
    severity: list[str] | None = None
    assignee_id: uuid.UUID | None = None
    unassigned: bool = False
    account_id: uuid.UUID | None = None
    rule: str | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None


SORT = {"created_at": Alert.created_at, "last_seen_at": Alert.last_seen_at, "risk_score": Alert.risk_score,
        "event_count": Alert.event_count}


def query(f: AlertFilter) -> Select:
    stmt = select(Alert, BankAccount).join(BankAccount, BankAccount.id == Alert.account_id)
    if f.status:
        stmt = stmt.where(Alert.status.in_(f.status))
    if f.severity:
        stmt = stmt.where(Alert.severity.in_(f.severity))
    if f.unassigned:
        stmt = stmt.where(Alert.assignee_id.is_(None))
    elif f.assignee_id:
        stmt = stmt.where(Alert.assignee_id == f.assignee_id)
    if f.account_id:
        stmt = stmt.where(Alert.account_id == f.account_id)
    if f.rule:
        stmt = stmt.where(Alert.triggered_rules.contains([f.rule]))
    if f.date_from:
        stmt = stmt.where(Alert.last_seen_at >= f.date_from)
    if f.date_to:
        stmt = stmt.where(Alert.last_seen_at < f.date_to)
    if f.q:
        t = like(f.q)
        digits = f.q.upper().removeprefix("ALT-").lstrip("0")
        stmt = stmt.where(or_(Alert.title.ilike(t, escape="\\"), BankAccount.holder_name.ilike(t, escape="\\"),
                              BankAccount.account_ref.ilike(t, escape="\\"),
                              cast(Alert.seq, String) == digits if digits.isdigit() else False))
    return stmt


def row(a: Alert, account: BankAccount) -> AlertRow:
    return AlertRow(
        id=a.id, reference=a.reference, title=a.title, severity=a.severity, risk_score=a.risk_score,
        status=a.status, created_at=a.created_at, account_id=a.account_id, holder_name=account.holder_name,
        account_ref=account.account_ref, triggered_rules=a.triggered_rules,
        assignee=UserRef.model_validate(a.assignee) if a.assignee else None, event_count=a.event_count,
        first_seen_at=a.first_seen_at, last_seen_at=a.last_seen_at, resolution=a.resolution,
        is_simulated=a.is_simulated)


async def listing(db: AsyncSession, f: AlertFilter, page: Page, sort: str) -> tuple[list[AlertRow], int]:
    rows, total = await paginate(db, query(f), page, ordering(sort, SORT, Alert.id))
    return [row(*r) for r in rows], total


async def linked_events(db: AsyncSession, alert_ids: list[uuid.UUID]) -> list[LinkedEvent]:
    links = (await db.scalars(select(AlertEvent).where(AlertEvent.alert_id.in_(alert_ids)))).all()
    ids = {x.subject_id for x in links}
    txns = {r[0].id: r for r in (await db.execute(ev.transactions(ev.EventFilter()).where(Transaction.id.in_(ids))))}
    auths = {r[0].id: r for r in (await db.execute(ev.auth_events(ev.EventFilter()).where(AuthEvent.id.in_(ids))))}
    ras = {ra.subject_id: ra for ra in await db.scalars(
        select(RiskAssessment).where(RiskAssessment.subject_id.in_(ids)))}
    out = []
    for sid in ids:
        ra = ev.assessment_out(ras[sid]) if sid in ras else None
        if sid in txns:
            out.append(LinkedEvent(subject_type="transaction", occurred_at=txns[sid][0].occurred_at,
                                   transaction=ev.txn_row(txns[sid]), assessment=ra))
        elif sid in auths:
            out.append(LinkedEvent(subject_type="auth_event", occurred_at=auths[sid][0].occurred_at,
                                   auth_event=ev.auth_row(auths[sid]), assessment=ra))
    return sorted(out, key=lambda e: e.occurred_at)


async def detail(db: AsyncSession, alert_id: uuid.UUID) -> AlertDetail:
    found = (await db.execute(query(AlertFilter()).where(Alert.id == alert_id))).one_or_none()
    if found is None:
        raise NotFound("Alert not found")
    a = found[0]
    events = await linked_events(db, [a.id])
    incidents = await db.scalars(select(Incident).join(IncidentAlert, IncidentAlert.incident_id == Incident.id)
                                 .where(IncidentAlert.alert_id == a.id).order_by(Incident.created_at.desc()))
    scored = [e.assessment for e in events if e.assessment]
    return AlertDetail(**row(*found).model_dump(), resolution_note=a.resolution_note, resolved_at=a.resolved_at,
                       events=events, incidents=[IncidentBrief.model_validate(i) for i in incidents],
                       top_assessment=max(scored, key=lambda s: s.score) if scored else None)


async def get_locked(db: AsyncSession, alert_id: uuid.UUID) -> Alert:
    alert = await db.scalar(select(Alert).where(Alert.id == alert_id).with_for_update(of=Alert))
    if alert is None:
        raise NotFound("Alert not found")
    return alert


async def assignable(db: AsyncSession, who: Principal, user_id: uuid.UUID | None) -> User | None:
    """Only active members of this organization who can work cases may be assigned."""
    if user_id is None:
        return None
    m = await db.scalar(select(UserRole).where(UserRole.user_id == user_id,
                                               UserRole.organization_id == who.org_id,
                                               UserRole.is_active.is_(True)))
    if m is None or m.role.code in ("viewer", "auditor"):
        raise AppError("That user cannot be assigned in this organization", code="invalid_assignee",
                       status_code=422)
    return m.user


def _ensure_open(alert: Alert) -> None:
    if alert.status == "resolved":
        raise Conflict("This alert is already resolved", code="alert_resolved")


async def assign(db: AsyncSession, who: Principal, ids: list[uuid.UUID], assignee_id: uuid.UUID | None) -> None:
    user = await assignable(db, who, assignee_id)
    for alert_id in sorted(set(ids)):  # fixed lock order avoids deadlocks between bulk requests
        alert = await get_locked(db, alert_id)
        _ensure_open(alert)
        before = alert.assignee.email if alert.assignee else None
        alert.assignee, alert.updated_at = user, utcnow()
        if user and alert.status == "new":
            alert.status = "triaged"
        await audit.by(db, who, "alert.assigned", "alert", alert.id, reference=alert.reference, before=before,
                       after=user.email if user else None)
    await db.commit()


async def set_status(db: AsyncSession, who: Principal, alert_id: uuid.UUID, status: str) -> None:
    alert = await get_locked(db, alert_id)
    _ensure_open(alert)
    if alert.status == "escalated":
        raise Conflict("An escalated alert is managed through its incident", code="alert_escalated")
    before, alert.status, alert.updated_at = alert.status, status, utcnow()
    await audit.by(db, who, "alert.status_changed", "alert", alert.id, reference=alert.reference, before=before,
                   after=status)
    await db.commit()


async def resolve_row(db: AsyncSession, who: Principal, alert: Alert, resolution: str, note: str) -> None:
    alert.status, alert.resolution, alert.resolution_note = "resolved", resolution, note or None
    alert.resolved_at = alert.updated_at = utcnow()
    await audit.by(db, who, "alert.resolved", "alert", alert.id, reference=alert.reference,
                   resolution=resolution)


async def resolve(db: AsyncSession, who: Principal, alert_id: uuid.UUID, resolution: str, note: str) -> None:
    alert = await get_locked(db, alert_id)
    _ensure_open(alert)
    await resolve_row(db, who, alert, resolution, note)
    await db.commit()

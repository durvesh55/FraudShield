"""Incident investigation workflow."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import Select, String, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Page, Principal
from app.core.errors import Conflict, NotFound
from app.db.base import utcnow
from app.models import Alert, AuditLog, BankAccount, Evidence, Incident, IncidentAlert, InvestigationNote
from app.repositories.listing import like, ordering, paginate
from app.schemas.cases import (
    EvidenceOut,
    IncidentCreate,
    IncidentDetail,
    IncidentPatch,
    IncidentRow,
    NoteOut,
    TimelineEntry,
)
from app.schemas.common import UserRef
from app.services import alerts as alert_svc
from app.services import audit

# "resolved" is only reachable through resolve(), which requires a conclusion.
TRANSITIONS: dict[str, set[str]] = {
    "open": {"investigating", "contained"},
    "investigating": {"open", "contained"},
    "contained": {"investigating"},
    "resolved": {"investigating", "closed"},
    "closed": set(),
}
ALERT_OUTCOME = {"confirmed_fraud": "true_positive", "false_positive": "false_positive",
                 "inconclusive": "benign", "customer_error": "benign"}
SEVERITY_PRIORITY = {"CRITICAL": "critical", "HIGH": "high", "MEDIUM": "medium", "LOW": "low"}


@dataclass(slots=True)
class IncidentFilter:
    q: str | None = None
    status: list[str] | None = None
    priority: list[str] | None = None
    assignee_id: uuid.UUID | None = None


SORT = {"created_at": Incident.created_at, "updated_at": Incident.updated_at}


def query(f: IncidentFilter) -> Select:
    n_alerts = (select(func.count()).where(IncidentAlert.incident_id == Incident.id)
                .correlate(Incident).scalar_subquery())
    n_evidence = (select(func.count()).where(Evidence.incident_id == Incident.id)
                  .correlate(Incident).scalar_subquery())
    stmt = select(Incident, n_alerts, n_evidence)
    if f.status:
        stmt = stmt.where(Incident.status.in_(f.status))
    if f.priority:
        stmt = stmt.where(Incident.priority.in_(f.priority))
    if f.assignee_id:
        stmt = stmt.where(Incident.assignee_id == f.assignee_id)
    if f.q:
        digits = f.q.upper().removeprefix("INC-").lstrip("0")
        stmt = stmt.where(or_(Incident.title.ilike(like(f.q), escape="\\"),
                              cast(Incident.seq, String) == digits if digits.isdigit() else False))
    return stmt


def _row(i: Incident, alerts: int, evidence: int) -> dict:
    return {"id": i.id, "reference": i.reference, "title": i.title, "priority": i.priority, "status": i.status,
            "created_at": i.created_at, "updated_at": i.updated_at, "resolution": i.resolution,
            "assignee": UserRef.model_validate(i.assignee) if i.assignee else None,
            "creator": UserRef.model_validate(i.creator) if i.creator else None, "alert_count": alerts,
            "evidence_count": evidence}


async def listing(db: AsyncSession, f: IncidentFilter, page: Page, sort: str) -> tuple[list[IncidentRow], int]:
    rows, total = await paginate(db, query(f), page, ordering(sort, SORT, Incident.id))
    return [IncidentRow(**_row(*r)) for r in rows], total


async def get(db: AsyncSession, incident_id: uuid.UUID, *, lock: bool = False) -> Incident:
    stmt = select(Incident).where(Incident.id == incident_id)
    incident = await db.scalar(stmt.with_for_update(of=Incident) if lock else stmt)
    if incident is None:
        raise NotFound("Incident not found")
    return incident


def ensure_editable(i: Incident) -> None:
    if i.status in ("resolved", "closed"):
        raise Conflict("This incident is resolved. Reopen it to make changes", code="incident_resolved")


def evidence_out(e: Evidence, reference: str) -> EvidenceOut:
    return EvidenceOut(
        id=e.id, incident_id=e.incident_id, incident_reference=reference, original_filename=e.original_filename,
        mime_type=e.mime_type, size_bytes=e.size_bytes, sha256=e.sha256, description=e.description,
        uploader=UserRef.model_validate(e.uploader) if e.uploader else None,
        verification_status=e.verification_status, last_verified_at=e.last_verified_at, created_at=e.created_at)


async def linked_alert_ids(db: AsyncSession, incident_id: uuid.UUID) -> list[uuid.UUID]:
    return list(await db.scalars(select(IncidentAlert.alert_id).where(IncidentAlert.incident_id == incident_id)))


async def detail(db: AsyncSession, who: Principal, incident_id: uuid.UUID) -> IncidentDetail:
    found = (await db.execute(query(IncidentFilter()).where(Incident.id == incident_id))).one_or_none()
    if found is None:
        raise NotFound("Incident not found")
    i = found[0]
    alerts = await db.execute(alert_svc.query(alert_svc.AlertFilter()).where(
        Alert.id.in_(await linked_alert_ids(db, i.id))).order_by(Alert.risk_score.desc()))
    notes = await db.scalars(select(InvestigationNote).where(InvestigationNote.incident_id == i.id)
                             .order_by(InvestigationNote.created_at))
    files = []
    if "evidence:read" in who.permissions:
        files = [evidence_out(e, i.reference) for e in await db.scalars(
            select(Evidence).where(Evidence.incident_id == i.id).order_by(Evidence.created_at))]
    return IncidentDetail(**_row(*found), description=i.description, resolution_summary=i.resolution_summary,
                          resolved_at=i.resolved_at, alerts=[alert_svc.row(*r) for r in alerts],
                          notes=[NoteOut.model_validate(n) for n in notes], evidence=files)


async def _link(db: AsyncSession, who: Principal, incident: Incident, ids: list[uuid.UUID]) -> None:
    linked = set(await linked_alert_ids(db, incident.id))
    for alert_id in sorted(set(ids) - linked):
        alert = await alert_svc.get_locked(db, alert_id)
        if alert.status == "resolved":
            raise Conflict(f"{alert.reference} is already resolved", code="alert_resolved")
        other = await db.scalar(select(Incident).join(IncidentAlert, IncidentAlert.incident_id == Incident.id)
                                .where(IncidentAlert.alert_id == alert.id,
                                       Incident.status.not_in(("resolved", "closed"))).limit(1))
        if other:
            raise Conflict(f"{alert.reference} is already part of {other.reference}", code="alert_linked")
        db.add(IncidentAlert(organization_id=who.org_id, incident_id=incident.id, alert_id=alert.id))
        alert.status, alert.updated_at = "escalated", utcnow()
        await audit.by(db, who, "incident.alert_linked", "incident", incident.id, reference=incident.reference,
                       alert=alert.reference, alert_id=alert.id)


async def create(db: AsyncSession, who: Principal, body: IncidentCreate) -> Incident:
    assignee = await alert_svc.assignable(db, who, body.assignee_id)
    incident = Incident(id=uuid.uuid4(), organization_id=who.org_id, title=body.title, status="open",
                        description=body.description, priority=body.priority, created_by=who.user_id,
                        assignee_id=assignee.id if assignee else None)
    db.add(incident)
    await db.flush()
    await db.refresh(incident)
    await audit.by(db, who, "incident.created", "incident", incident.id, reference=incident.reference,
                   priority=incident.priority, assignee=assignee.email if assignee else None)
    await _link(db, who, incident, body.alert_ids)
    await db.commit()
    return incident


async def from_alert(db: AsyncSession, who: Principal, alert_id: uuid.UUID, title: str | None,
                     description: str, priority: str | None) -> Incident:
    alert = await alert_svc.get_locked(db, alert_id)
    holder = await db.scalar(select(BankAccount.holder_name).where(BankAccount.id == alert.account_id))
    can_own = alert.assignee_id or who.user_id
    return await create(db, who, IncidentCreate(
        title=title or f"{alert.title}: {holder}"[:200], description=description,
        priority=priority or SEVERITY_PRIORITY[alert.severity], assignee_id=can_own, alert_ids=[alert.id]))


async def link_alerts(db: AsyncSession, who: Principal, incident_id: uuid.UUID, ids: list[uuid.UUID]) -> None:
    incident = await get(db, incident_id, lock=True)
    ensure_editable(incident)
    await _link(db, who, incident, ids)
    incident.updated_at = utcnow()
    await db.commit()


async def patch(db: AsyncSession, who: Principal, incident_id: uuid.UUID, body: IncidentPatch) -> None:
    i = await get(db, incident_id, lock=True)
    changes = body.model_dump(exclude_none=True)
    status = changes.pop("status", None)
    if changes:
        ensure_editable(i)
        before = {k: getattr(i, k) for k in changes}
        for key, value in changes.items():
            setattr(i, key, value)
        await audit.by(db, who, "incident.updated", "incident", i.id, reference=i.reference, before=before,
                       after=changes)
    if status and status != i.status:
        if status not in TRANSITIONS[i.status]:
            raise Conflict(f"An incident cannot go from {i.status} to {status}", code="invalid_transition")
        reopened = i.status == "resolved" and status == "investigating"
        before_status, i.status = i.status, status
        if reopened:
            i.resolution = i.resolution_summary = i.resolved_at = None
        await audit.by(db, who, "incident.reopened" if reopened else "incident.status_changed", "incident", i.id,
                       reference=i.reference, before=before_status, after=status)
    i.updated_at = utcnow()
    await db.commit()


async def assign(db: AsyncSession, who: Principal, incident_id: uuid.UUID, assignee_id: uuid.UUID | None) -> None:
    i = await get(db, incident_id, lock=True)
    ensure_editable(i)
    user = await alert_svc.assignable(db, who, assignee_id)
    before = i.assignee.email if i.assignee else None
    i.assignee, i.updated_at = user, utcnow()
    await audit.by(db, who, "incident.assigned", "incident", i.id, reference=i.reference, before=before,
                   after=user.email if user else None)
    await db.commit()


async def add_note(db: AsyncSession, who: Principal, incident_id: uuid.UUID, body: str) -> NoteOut:
    i = await get(db, incident_id, lock=True)
    ensure_editable(i)
    note = InvestigationNote(id=uuid.uuid4(), organization_id=who.org_id, incident_id=i.id, body=body,
                             author_id=who.user_id)
    db.add(note)
    i.updated_at = utcnow()
    if i.status == "open":
        i.status = "investigating"
    await audit.by(db, who, "incident.note_added", "incident", i.id, reference=i.reference, note_id=note.id)
    await db.commit()
    return NoteOut(id=note.id, body=note.body, author=UserRef.model_validate(who.user),
                   created_at=note.created_at)


async def resolve(db: AsyncSession, who: Principal, incident_id: uuid.UUID, resolution: str, summary: str) -> None:
    """Close out the incident and every alert linked to it with a matching outcome."""
    i = await get(db, incident_id, lock=True)
    ensure_editable(i)
    i.status, i.resolution, i.resolution_summary = "resolved", resolution, summary
    i.resolved_at = i.updated_at = utcnow()
    await audit.by(db, who, "incident.resolved", "incident", i.id, reference=i.reference, resolution=resolution)
    for alert_id in sorted(await linked_alert_ids(db, i.id)):
        alert = await alert_svc.get_locked(db, alert_id)
        if alert.status != "resolved":
            await alert_svc.resolve_row(db, who, alert, ALERT_OUTCOME[resolution], f"Resolved with {i.reference}")
    await db.commit()


_AUDIT_TITLES = {
    "incident.created": "Incident opened", "incident.updated": "Details updated",
    "incident.status_changed": "Status changed", "incident.reopened": "Incident reopened",
    "incident.assigned": "Assignment changed", "incident.alert_linked": "Alert linked",
    "incident.note_added": "Note added", "incident.resolved": "Incident resolved",
    "evidence.uploaded": "Evidence uploaded", "evidence.verified": "Evidence verified",
    "evidence.downloaded": "Evidence downloaded", "report.exported": "Report exported",
}


def _describe(entry: AuditLog) -> str | None:
    d = entry.details
    if entry.action in ("incident.status_changed", "incident.assigned", "incident.reopened"):
        return f"{d.get('before') or 'Unassigned'} → {d.get('after') or 'Unassigned'}"
    if entry.action == "incident.updated":
        return ", ".join(f"{k}: {v}" for k, v in d.get("after", {}).items() if k != "description") or "description"
    if entry.action.startswith("evidence."):
        return " · ".join(str(x) for x in (d.get("filename"), d.get("status")) if x)
    return d.get("alert") or d.get("resolution") or d.get("format")


async def timeline(db: AsyncSession, who: Principal, incident_id: uuid.UUID) -> list[TimelineEntry]:
    """Banking events and analyst actions on one axis."""
    from app.detection.rules.catalog import format_money

    i = await get(db, incident_id)
    out: list[TimelineEntry] = []
    for e in await alert_svc.linked_events(db, await linked_alert_ids(db, i.id)):
        why = "; ".join(h.explanation for h in e.assessment.hits) if e.assessment else None
        if e.transaction:
            t = e.transaction
            out.append(TimelineEntry(
                at=e.occurred_at, kind="transaction", link=f"/transactions/{t.id}", detail=why, actor=t.holder_name,
                title=f"{t.txn_type.capitalize()} of {format_money(float(t.amount), t.currency)}"
                      f"{f' to {t.beneficiary_name}' if t.beneficiary_name else ''} (risk {t.risk_score})"))
        elif e.auth_event:
            a = e.auth_event
            out.append(TimelineEntry(at=e.occurred_at, kind="auth_event", detail=why, actor=a.holder_name,
                                     title=f"{a.event_type.replace('_', ' ').capitalize()} {a.outcome}"))
    entries = await db.scalars(select(AuditLog).where(AuditLog.target_type == "incident",
                                                      AuditLog.target_id == str(i.id)).order_by(AuditLog.seq))
    out += [TimelineEntry(at=r.created_at, kind="action", title=_AUDIT_TITLES.get(r.action, r.action),
                          detail=_describe(r), actor=r.actor_email) for r in entries
            if "evidence:read" in who.permissions or not r.action.startswith("evidence.")]
    return sorted(out, key=lambda t: t.at)

from __future__ import annotations

import asyncio
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select

from app.api.deps import DbSession, Page, Principal, require
from app.core.permissions import P
from app.db.base import utcnow
from app.models import AuditLog, Transaction
from app.reports import csv_export, incident_pdf
from app.repositories import events as ev
from app.schemas.cases import AlertStatus, AuditRow, Severity
from app.services import alerts as alert_svc
from app.services import audit
from app.services import auth as auth_svc
from app.services import incidents as incident_svc
from app.services.ranges import DateRange

router = APIRouter(prefix="/reports", tags=["reports"])
Export = Annotated[Principal, Depends(require(P.REPORTS_EXPORT))]
MAX_ROWS = 50_000


def _file(body: bytes, media: str, name: str) -> Response:
    return Response(body, media_type=media, headers={
        "Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


async def _log(db, who: Principal, fmt: str, report: str, target: str | None = None, target_id=None, **extra):
    await audit.by(db, who, "report.exported", target, target_id, format=fmt, report=report, **extra)
    await db.commit()


@router.get("/incidents/{incident_id}.pdf", response_class=Response)
async def incident_report_pdf(incident_id: uuid.UUID, db: DbSession, who: Export):
    d = await incident_svc.detail(db, who, incident_id)
    events = await alert_svc.linked_events(db, [a.id for a in d.alerts])
    timeline = await incident_svc.timeline(db, who, incident_id)
    pdf = await asyncio.to_thread(incident_pdf.render, auth_svc.organization_out(who.organization), d, events,
                                  timeline, who.user.full_name, utcnow())
    await _log(db, who, "pdf", "incident", "incident", d.id, reference=d.reference)
    return _file(pdf, "application/pdf", f"{d.reference}-report.pdf")


@router.get("/incidents/{incident_id}.csv", response_class=Response)
async def incident_report_csv(incident_id: uuid.UUID, db: DbSession, who: Export):
    d = await incident_svc.detail(db, who, incident_id)
    body = csv_export.render(["incident", "time", "type", "event", "detail", "who"], (
        [d.reference, t.at, t.kind, t.title, t.detail, t.actor] for t in await incident_svc.timeline(db, who, d.id)))
    await _log(db, who, "csv", "incident", "incident", d.id, reference=d.reference)
    return _file(body, "text/csv; charset=utf-8", f"{d.reference}-timeline.csv")


@router.get("/transactions.csv", response_class=Response)
async def transactions_csv(db: DbSession, who: Export, period: DateRange,
                           level: Annotated[list[Severity] | None, Query()] = None):
    f = ev.EventFilter(level=level, date_from=period[0], date_to=period[1])
    rows = (await db.execute(ev.transactions(f).order_by(Transaction.occurred_at).limit(MAX_ROWS))).all()
    fields = ["external_event_id", "occurred_at", "account_ref", "holder_name", "beneficiary_name", "amount",
              "currency", "channel", "txn_type", "status", "risk_score", "risk_level", "is_simulated"]
    body = csv_export.render(fields, ([getattr(r, k) for k in fields] for r in map(ev.txn_row, rows)))
    await _log(db, who, "csv", "transactions", rows=len(rows))
    return _file(body, "text/csv; charset=utf-8", "transactions.csv")


@router.get("/alerts.csv", response_class=Response)
async def alerts_csv(db: DbSession, who: Export, period: DateRange,
                     severity: Annotated[list[Severity] | None, Query()] = None,
                     status: Annotated[list[AlertStatus] | None, Query()] = None):
    rows, _ = await alert_svc.listing(
        db, alert_svc.AlertFilter(severity=severity, status=status, date_from=period[0], date_to=period[1]),
        Page(1, MAX_ROWS), "-last_seen_at")
    fields = ["reference", "title", "severity", "risk_score", "status", "resolution", "holder_name", "account_ref",
              "event_count", "first_seen_at", "last_seen_at", "is_simulated"]
    body = csv_export.render([*fields, "triggered_rules", "assignee"], (
        [*(getattr(r, k) for k in fields), " ".join(r.triggered_rules), r.assignee.email if r.assignee else None]
        for r in rows))
    await _log(db, who, "csv", "alerts", rows=len(rows))
    return _file(body, "text/csv; charset=utf-8", "alerts.csv")


@router.get("/history", response_model=list[AuditRow])
async def history(db: DbSession, who: Export, limit: Annotated[int, Query(ge=1, le=100)] = 25):
    return list(await db.scalars(select(AuditLog).where(AuditLog.action == "report.exported")
                                 .order_by(AuditLog.seq.desc()).limit(limit)))

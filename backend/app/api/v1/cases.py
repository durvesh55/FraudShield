from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import or_, select
from starlette.datastructures import UploadFile as StarletteUploadFile

from app.api.deps import DbSession, Paging, Principal, require
from app.core.permissions import P
from app.models import Evidence, Incident
from app.repositories.listing import like, ordering, page_out, paginate
from app.schemas import cases as s
from app.schemas.common import PageOut
from app.services import alerts as alert_svc
from app.services import audit
from app.services import evidence as evidence_svc
from app.services import incidents as incident_svc

alerts = APIRouter(prefix="/alerts", tags=["alerts"])
incidents = APIRouter(prefix="/incidents", tags=["incidents"])
evidence = APIRouter(prefix="/evidence", tags=["evidence"])

ReadAlerts = Annotated[Principal, Depends(require(P.ALERTS_READ))]
WriteAlerts = Annotated[Principal, Depends(require(P.ALERTS_WRITE))]
ReadCases = Annotated[Principal, Depends(require(P.INCIDENTS_READ))]
WriteCases = Annotated[Principal, Depends(require(P.INCIDENTS_WRITE))]
ReadEvidence = Annotated[Principal, Depends(require(P.EVIDENCE_READ))]
WriteEvidence = Annotated[Principal, Depends(require(P.EVIDENCE_WRITE))]
Search = Annotated[str | None, Query(max_length=100)]


# -- alerts ------------------------------------------------------------------------------------
@alerts.get("", response_model=PageOut[s.AlertRow])
async def list_alerts(
    db: DbSession, who: ReadAlerts, page: Paging, q: Search = None,
    status: Annotated[list[s.AlertStatus] | None, Query()] = None,
    severity: Annotated[list[s.Severity] | None, Query()] = None, assignee: str | None = None,
    account_id: uuid.UUID | None = None, rule: Annotated[str | None, Query(pattern=r"^FS-\d{3}$")] = None,
    date_from: AwareDatetime | None = None, date_to: AwareDatetime | None = None, sort: str = "-last_seen_at",
):
    """`assignee` accepts `me`, `none` or a user id."""
    f = alert_svc.AlertFilter(q=q, status=status, severity=severity, account_id=account_id, rule=rule,
                              date_from=date_from, date_to=date_to, unassigned=assignee == "none",
                              assignee_id=_assignee(assignee, who))
    rows, total = await alert_svc.listing(db, f, page, sort)
    return page_out(rows, total, page)


def _assignee(value: str | None, who: Principal) -> uuid.UUID | None:
    if value in (None, "", "none"):
        return None
    if value == "me":
        return who.user_id
    try:
        return uuid.UUID(value)
    except ValueError:
        return uuid.UUID(int=0)  # matches nobody


@alerts.post("/assign", status_code=204, summary="Assign up to 100 alerts at once")
async def bulk_assign(body: s.BulkAssignIn, db: DbSession, who: WriteAlerts):
    await alert_svc.assign(db, who, body.alert_ids, body.assignee_id)


@alerts.get("/{alert_id}", response_model=s.AlertDetail)
async def get_alert(alert_id: uuid.UUID, db: DbSession, who: ReadAlerts):
    out = await alert_svc.detail(db, alert_id)
    if who.organization.settings.get("audit_reads"):
        await audit.by(db, who, "alert.viewed", "alert", alert_id, reference=out.reference)
        await db.commit()
    return out


@alerts.post("/{alert_id}/assign", response_model=s.AlertDetail)
async def assign_alert(alert_id: uuid.UUID, body: s.AssignIn, db: DbSession, who: WriteAlerts):
    await alert_svc.assign(db, who, [alert_id], body.assignee_id)
    return await alert_svc.detail(db, alert_id)


@alerts.post("/{alert_id}/status", response_model=s.AlertDetail)
async def alert_status(alert_id: uuid.UUID, body: s.AlertStatusIn, db: DbSession, who: WriteAlerts):
    await alert_svc.set_status(db, who, alert_id, body.status)
    return await alert_svc.detail(db, alert_id)


@alerts.post("/{alert_id}/resolve", response_model=s.AlertDetail)
async def resolve_alert(alert_id: uuid.UUID, body: s.AlertResolveIn, db: DbSession, who: WriteAlerts):
    await alert_svc.resolve(db, who, alert_id, body.resolution, body.note)
    return await alert_svc.detail(db, alert_id)


@alerts.post("/{alert_id}/escalate", response_model=s.IncidentDetail, status_code=201,
             summary="Open an incident from this alert")
async def escalate(alert_id: uuid.UUID, body: s.EscalateIn, db: DbSession, who: WriteAlerts, _: WriteCases):
    incident = await incident_svc.from_alert(db, who, alert_id, body.title, body.description, body.priority)
    return await incident_svc.detail(db, who, incident.id)


# -- incidents ---------------------------------------------------------------------------------
@incidents.get("", response_model=PageOut[s.IncidentRow])
async def list_incidents(
    db: DbSession, who: ReadCases, page: Paging, q: Search = None,
    status: Annotated[list[s.IncidentStatus] | None, Query()] = None,
    priority: Annotated[list[s.Priority] | None, Query()] = None, assignee: str | None = None,
    sort: str = "-updated_at",
):
    f = incident_svc.IncidentFilter(q=q, status=status, priority=priority, assignee_id=_assignee(assignee, who))
    rows, total = await incident_svc.listing(db, f, page, sort)
    return page_out(rows, total, page)


@incidents.post("", response_model=s.IncidentDetail, status_code=201)
async def create_incident(body: s.IncidentCreate, db: DbSession, who: WriteCases):
    incident = await incident_svc.create(db, who, body)
    return await incident_svc.detail(db, who, incident.id)


@incidents.get("/{incident_id}", response_model=s.IncidentDetail)
async def get_incident(incident_id: uuid.UUID, db: DbSession, who: ReadCases):
    return await incident_svc.detail(db, who, incident_id)


@incidents.patch("/{incident_id}", response_model=s.IncidentDetail)
async def patch_incident(incident_id: uuid.UUID, body: s.IncidentPatch, db: DbSession, who: WriteCases):
    await incident_svc.patch(db, who, incident_id, body)
    return await incident_svc.detail(db, who, incident_id)


@incidents.post("/{incident_id}/assign", response_model=s.IncidentDetail)
async def assign_incident(incident_id: uuid.UUID, body: s.AssignIn, db: DbSession, who: WriteCases):
    await incident_svc.assign(db, who, incident_id, body.assignee_id)
    return await incident_svc.detail(db, who, incident_id)


@incidents.post("/{incident_id}/alerts", response_model=s.IncidentDetail)
async def link_alerts(incident_id: uuid.UUID, body: s.LinkAlertsIn, db: DbSession, who: WriteCases):
    await incident_svc.link_alerts(db, who, incident_id, body.alert_ids)
    return await incident_svc.detail(db, who, incident_id)


@incidents.post("/{incident_id}/notes", response_model=s.NoteOut, status_code=201)
async def add_note(incident_id: uuid.UUID, body: s.NoteIn, db: DbSession, who: WriteCases):
    return await incident_svc.add_note(db, who, incident_id, body.body)


@incidents.get("/{incident_id}/timeline", response_model=list[s.TimelineEntry])
async def incident_timeline(incident_id: uuid.UUID, db: DbSession, who: ReadCases):
    return await incident_svc.timeline(db, who, incident_id)


@incidents.post("/{incident_id}/resolve", response_model=s.IncidentDetail)
async def resolve_incident(incident_id: uuid.UUID, body: s.IncidentResolveIn, db: DbSession, who: WriteCases):
    await incident_svc.resolve(db, who, incident_id, body.resolution, body.summary)
    return await incident_svc.detail(db, who, incident_id)


# -- evidence ----------------------------------------------------------------------------------
EVIDENCE_SORT = {"created_at": Evidence.created_at, "size_bytes": Evidence.size_bytes,
                 "original_filename": Evidence.original_filename}


@evidence.get("", response_model=PageOut[s.EvidenceOut])
async def list_evidence(
    db: DbSession, who: ReadEvidence, page: Paging, q: Search = None,
    status: Literal["verified", "mismatch", "missing", "unverified"] | None = None, sort: str = "-created_at",
):
    stmt = select(Evidence.id).join(Incident, Incident.id == Evidence.incident_id)
    if q:
        stmt = stmt.where(or_(Evidence.original_filename.ilike(like(q), escape="\\"), Evidence.sha256 == q.lower()))
    if status:
        stmt = stmt.where(Evidence.verification_status == status)
    ids, total = await paginate(db, stmt, page, ordering(sort, EVIDENCE_SORT, Evidence.id))
    return page_out([evidence_svc_out(await evidence_svc.get(db, i)) for (i,) in ids], total, page)


def evidence_svc_out(found: tuple[Evidence, str]) -> s.EvidenceOut:
    return incident_svc.evidence_out(*found)


class UploadIn(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")

    incident_id: uuid.UUID
    file: StarletteUploadFile
    description: str = Field(default="", max_length=500)


UPLOAD_SCHEMA = {"requestBody": {"required": True, "content": {"multipart/form-data": {"schema": {
    "type": "object", "required": ["incident_id", "file"], "properties": {
        "incident_id": {"type": "string", "format": "uuid"}, "file": {"type": "string", "format": "binary"},
        "description": {"type": "string", "maxLength": 500}}}}}}}


@evidence.post("", response_model=s.EvidenceOut, status_code=201, openapi_extra=UPLOAD_SCHEMA)
async def upload_evidence(request: Request, db: DbSession, who: WriteEvidence):
    # The form is read here, not declared as a parameter: FastAPI would parse the whole body, and spool it
    # to disk, before checking who is asking.
    await db.commit()  # and no database connection is held while a slow client uploads
    async with request.form(max_files=1, max_fields=5) as form:
        try:
            body = UploadIn.model_validate(dict(form))
        except ValidationError as exc:
            raise RequestValidationError(exc.errors(include_url=False)) from exc
        return evidence_svc_out(await evidence_svc.upload(db, who, body.incident_id, body.file, body.description))


@evidence.get("/{evidence_id}", response_model=s.EvidenceOut)
async def get_evidence(evidence_id: uuid.UUID, db: DbSession, who: ReadEvidence):
    return evidence_svc_out(await evidence_svc.get(db, evidence_id))


@evidence.post("/{evidence_id}/verify", response_model=s.EvidenceOut)
async def verify_evidence(evidence_id: uuid.UUID, db: DbSession, who: ReadEvidence):
    return evidence_svc_out(await evidence_svc.verify(db, who, evidence_id))


@evidence.get("/{evidence_id}/download", summary="Download after an integrity check (audited)")
async def download_evidence(evidence_id: uuid.UUID, db: DbSession, who: ReadEvidence):
    row, path = await evidence_svc.open_for_download(db, who, evidence_id)
    # Always octet-stream + attachment, so a browser never renders uploaded content on our origin.
    return FileResponse(path, media_type="application/octet-stream", filename=row.original_filename,
                        headers={"Cache-Control": "no-store", "X-Evidence-SHA256": row.sha256})

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.schemas.common import ApiInput, ApiModel, UserRef
from app.schemas.events import AlertBrief, AssessmentOut, AuthEventRow, TransactionRow

AlertStatus = Literal["new", "triaged", "in_progress", "escalated", "resolved"]
AlertResolution = Literal["true_positive", "false_positive", "benign", "duplicate"]
Severity = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
Priority = Literal["critical", "high", "medium", "low"]
IncidentStatus = Literal["open", "investigating", "contained", "resolved", "closed"]
IncidentResolution = Literal["confirmed_fraud", "false_positive", "inconclusive", "customer_error"]


class AlertRow(AlertBrief):
    account_id: uuid.UUID
    holder_name: str
    account_ref: str
    triggered_rules: list[str]
    assignee: UserRef | None
    event_count: int
    first_seen_at: datetime
    last_seen_at: datetime
    resolution: str | None
    is_simulated: bool


class IncidentBrief(ApiModel):
    id: uuid.UUID
    reference: str
    title: str
    priority: str
    status: str
    created_at: datetime


class LinkedEvent(ApiModel):
    subject_type: str
    occurred_at: datetime
    transaction: TransactionRow | None = None
    auth_event: AuthEventRow | None = None
    assessment: AssessmentOut | None = None


class AlertDetail(AlertRow):
    resolution_note: str | None
    resolved_at: datetime | None
    events: list[LinkedEvent]
    incidents: list[IncidentBrief]
    top_assessment: AssessmentOut | None


class AssignIn(ApiInput):
    assignee_id: uuid.UUID | None


class BulkAssignIn(AssignIn):
    alert_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)


class AlertStatusIn(ApiInput):
    status: Literal["new", "triaged", "in_progress"]


class AlertResolveIn(ApiInput):
    resolution: AlertResolution
    note: str = Field(default="", max_length=4000)


class EscalateIn(ApiInput):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str = Field(default="", max_length=10_000)
    priority: Priority | None = None


class IncidentCreate(ApiInput):
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(default="", max_length=10_000)
    priority: Priority = "medium"
    assignee_id: uuid.UUID | None = None
    alert_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)


class IncidentPatch(ApiInput):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = Field(default=None, max_length=10_000)
    priority: Priority | None = None
    status: Literal["open", "investigating", "contained", "closed"] | None = None


class IncidentResolveIn(ApiInput):
    resolution: IncidentResolution
    summary: str = Field(min_length=10, max_length=10_000)


class LinkAlertsIn(ApiInput):
    alert_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)


class NoteIn(ApiInput):
    body: str = Field(min_length=1, max_length=10_000)


class NoteOut(ApiModel):
    id: uuid.UUID
    body: str
    author: UserRef | None
    created_at: datetime


class EvidenceOut(ApiModel):
    id: uuid.UUID
    incident_id: uuid.UUID
    incident_reference: str
    original_filename: str
    mime_type: str
    size_bytes: int
    sha256: str
    description: str
    uploader: UserRef | None
    verification_status: str
    last_verified_at: datetime | None
    created_at: datetime


class IncidentRow(IncidentBrief):
    assignee: UserRef | None
    creator: UserRef | None
    alert_count: int
    evidence_count: int
    updated_at: datetime
    resolution: str | None


class IncidentDetail(IncidentRow):
    description: str
    resolution_summary: str | None
    resolved_at: datetime | None
    alerts: list[AlertRow]
    notes: list[NoteOut]
    evidence: list[EvidenceOut]


class TimelineEntry(ApiModel):
    at: datetime
    kind: str
    title: str
    detail: str | None = None
    actor: str | None = None
    link: str | None = None


class AuditRow(ApiModel):
    id: uuid.UUID
    seq: int
    action: str
    actor_id: uuid.UUID | None
    actor_email: str | None
    target_type: str | None
    target_id: str | None
    ip_address: str | None
    user_agent: str | None
    details: dict[str, Any]
    hash: str
    created_at: datetime


class ChainOut(ApiModel):
    valid: bool
    checked: int
    broken_at: str | None
    head_hash: str | None

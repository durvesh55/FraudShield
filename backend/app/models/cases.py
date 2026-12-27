from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TenantOwned, Timestamped, UUIDPk, utcnow
from app.models.tenancy import User

ALERT_OPEN_STATUSES = ("new", "triaged", "in_progress", "escalated")
ALERT_STATUSES = (*ALERT_OPEN_STATUSES, "resolved")
ALERT_RESOLUTIONS = ("true_positive", "false_positive", "benign", "duplicate")
INCIDENT_STATUSES = ("open", "investigating", "contained", "resolved", "closed")
INCIDENT_PRIORITIES = ("critical", "high", "medium", "low")
INCIDENT_RESOLUTIONS = ("confirmed_fraud", "false_positive", "inconclusive", "customer_error")


class Alert(UUIDPk, TenantOwned, Timestamped, Base):
    __tablename__ = "alerts"
    __table_args__ = (
        CheckConstraint(f"status IN {ALERT_STATUSES}", name="status"),
        CheckConstraint("severity IN ('LOW','MEDIUM','HIGH','CRITICAL')", name="severity"),
        CheckConstraint("risk_score BETWEEN 0 AND 100", name="score_range"),
        # At most one OPEN alert per dedup key (account + first event) - enforced by the database.
        Index("uq_alerts_open_dedup", "organization_id", "dedup_key", unique=True,
              postgresql_where=text("status <> 'resolved'")),
        Index("ix_alerts_org_status", "organization_id", "status"),
        Index("ix_alerts_org_created", "organization_id", "created_at"),
    )

    seq: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("nextval('alert_ref_seq')"))
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bank_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    dedup_key: Mapped[str] = mapped_column(String(120), nullable=False)
    severity: Mapped[str] = mapped_column(String(10), nullable=False)
    risk_score: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="new")
    triggered_rules: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    resolution: Mapped[str | None] = mapped_column(String(20))
    resolution_note: Mapped[str | None] = mapped_column(Text)
    event_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    assignee: Mapped[User | None] = relationship(lazy="joined")

    @property
    def reference(self) -> str:
        return f"ALT-{self.seq:06d}"


class AlertEvent(UUIDPk, TenantOwned, Timestamped, Base):
    __tablename__ = "alert_events"
    __table_args__ = (UniqueConstraint("alert_id", "subject_type", "subject_id", name="uq_alert_events_subject"),)

    alert_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("alerts.id", ondelete="CASCADE"), nullable=False, index=True)
    subject_type: Mapped[str] = mapped_column(String(20), nullable=False)
    subject_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    assessment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("risk_assessments.id", ondelete="SET NULL"))


class Incident(UUIDPk, TenantOwned, Timestamped, Base):
    __tablename__ = "incidents"
    __table_args__ = (
        CheckConstraint(f"status IN {INCIDENT_STATUSES}", name="status"),
        CheckConstraint(f"priority IN {INCIDENT_PRIORITIES}", name="priority"),
        Index("ix_incidents_org_status", "organization_id", "status"),
    )

    seq: Mapped[int] = mapped_column(BigInteger, nullable=False,
                                     server_default=text("nextval('incident_ref_seq')"))
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    priority: Mapped[str] = mapped_column(String(10), nullable=False, default="medium")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    resolution: Mapped[str | None] = mapped_column(String(20))
    resolution_summary: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    assignee: Mapped[User | None] = relationship(lazy="joined", foreign_keys=[assignee_id])
    creator: Mapped[User | None] = relationship(lazy="joined", foreign_keys=[created_by])

    @property
    def reference(self) -> str:
        return f"INC-{self.seq:05d}"


class IncidentAlert(UUIDPk, TenantOwned, Timestamped, Base):
    __tablename__ = "incident_alerts"
    __table_args__ = (UniqueConstraint("incident_id", "alert_id", name="uq_incident_alerts_pair"),)

    incident_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True)
    alert_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("alerts.id", ondelete="CASCADE"), nullable=False, index=True)


class InvestigationNote(UUIDPk, TenantOwned, Timestamped, Base):
    __tablename__ = "investigation_notes"

    incident_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True)
    author_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    body: Mapped[str] = mapped_column(Text, nullable=False)

    author: Mapped[User | None] = relationship(lazy="joined")


class Evidence(UUIDPk, TenantOwned, Timestamped, Base):
    __tablename__ = "evidence"
    __table_args__ = (
        CheckConstraint("size_bytes > 0", name="size_positive"),
        CheckConstraint("verification_status IN ('verified','mismatch','missing','unverified')",
                        name="verification_status"),
    )

    incident_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    verification_status: Mapped[str] = mapped_column(String(12), nullable=False, default="verified")
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    uploader: Mapped[User | None] = relationship(lazy="joined")


class StoredFile(UUIDPk, TenantOwned, Timestamped, Base):
    """Copy of an evidence or model file. Used only with FS_FILE_STORE=database."""

    __tablename__ = "stored_files"

    path: Mapped[str] = mapped_column(String(500), nullable=False, unique=True)  # below FS_DATA_DIR
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    signature: Mapped[str] = mapped_column(String(64), nullable=False)


class AuditLog(UUIDPk, Base):
    """Append-only, hash-chained audit trail. UPDATE/DELETE are revoked from the app role."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_org_created", "organization_id", "created_at"),
        Index("ix_audit_logs_org_target", "organization_id", "target_type", "target_id"),
        Index("ix_audit_logs_org_action", "organization_id", "action"),
    )

    seq: Mapped[int] = mapped_column(BigInteger, nullable=False, unique=True,
                                     server_default=text("nextval('audit_log_seq')"))
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    actor_email: Mapped[str | None] = mapped_column(String(320))
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    target_type: Mapped[str | None] = mapped_column(String(40))
    target_id: Mapped[str | None] = mapped_column(String(64))
    ip_address: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class SimulationRun(UUIDPk, TenantOwned, Timestamped, Base):
    __tablename__ = "simulation_runs"
    __table_args__ = (
        CheckConstraint("status IN ('pending','running','completed','stopped','failed')", name="status"),
    )

    scenario: Mapped[str] = mapped_column(String(60), nullable=False)
    seed: Mapped[int] = mapped_column(Integer, nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    events_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    events_generated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    alerts_generated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # detects orphaned runs
    error: Mapped[str | None] = mapped_column(Text)

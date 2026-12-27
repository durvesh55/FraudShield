"""Declarative base and shared column helpers."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, MetaData, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


class UUIDPk:
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


class Timestamped:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class TenantOwned:
    """Rows owned by an organization; protected by an RLS policy on organization_id."""

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )


# Tables whose RLS policy is the plain tenant predicate. The first migration uses the initial list, so never
# change that one: add later tables to TENANT_TABLES, which the tenant-isolation tests use.
INITIAL_TENANT_TABLES = [
    "bank_accounts", "beneficiaries", "account_devices", "transactions", "auth_events",
    "event_ingestion_logs", "detection_rules", "risk_assessments", "rule_hits", "model_versions",
    "model_predictions", "alerts", "alert_events", "incidents", "incident_alerts",
    "investigation_notes", "evidence", "simulation_runs",
]
TENANT_TABLES = [*INITIAL_TENANT_TABLES, "api_keys", "stored_files"]

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TenantOwned, Timestamped, UUIDPk, utcnow


class BankAccount(UUIDPk, TenantOwned, Timestamped, Base):
    __tablename__ = "bank_accounts"
    __table_args__ = (UniqueConstraint("organization_id", "account_ref", name="uq_bank_accounts_ref"),)

    account_ref: Mapped[str] = mapped_column(String(40), nullable=False)
    account_number_masked: Mapped[str] = mapped_column(String(32), nullable=False)
    holder_name: Mapped[str] = mapped_column(String(200), nullable=False)
    account_type: Mapped[str] = mapped_column(String(20), nullable=False, default="savings")
    branch_city: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    # Behavioural baseline used by detection (avg/p95 amount, active hours, daily volume...)
    baseline: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Beneficiary(UUIDPk, TenantOwned, Timestamped, Base):
    __tablename__ = "beneficiaries"
    __table_args__ = (Index("ix_beneficiaries_account_added", "account_id", "added_at"),)

    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bank_accounts.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    bank_name: Mapped[str] = mapped_column(String(120), nullable=False)
    ifsc: Mapped[str] = mapped_column(String(11), nullable=False)
    account_number_masked: Mapped[str] = mapped_column(String(32), nullable=False)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    external_event_id: Mapped[str | None] = mapped_column(String(120))
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    simulation_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)


class AccountDevice(UUIDPk, TenantOwned, Base):
    """Devices and IP prefixes previously seen for an account (baseline for FS-005)."""

    __tablename__ = "account_devices"
    __table_args__ = (UniqueConstraint("account_id", "kind", "value", name="uq_account_devices_value"),
                      CheckConstraint("kind IN ('device','ip_prefix')", name="kind"))

    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bank_accounts.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    value: Mapped[str] = mapped_column(String(200), nullable=False)
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    # Set when a simulation run introduced the device, so a reset can forget it again.
    simulation_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)


class Transaction(UUIDPk, TenantOwned, Timestamped, Base):
    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint("organization_id", "external_event_id", name="uq_transactions_event"),
        CheckConstraint("amount > 0", name="amount_positive"),
        Index("ix_transactions_account_time", "account_id", "occurred_at"),
        Index("ix_transactions_org_time", "organization_id", "occurred_at"),
    )

    external_event_id: Mapped[str] = mapped_column(String(120), nullable=False)
    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bank_accounts.id", ondelete="CASCADE"), nullable=False)
    beneficiary_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("beneficiaries.id", ondelete="SET NULL"))
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    channel: Mapped[str] = mapped_column(String(20), nullable=False)
    txn_type: Mapped[str] = mapped_column(String(20), nullable=False, default="transfer")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="completed")
    ip_address: Mapped[str | None] = mapped_column(String(64))
    device_id: Mapped[str | None] = mapped_column(String(200))
    location_city: Mapped[str | None] = mapped_column(String(80))
    description: Mapped[str | None] = mapped_column(String(300))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    simulation_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    scenario: Mapped[str | None] = mapped_column(String(60))
    sim_label: Mapped[str | None] = mapped_column(String(10))  # ground truth for SIMULATED events only

    account: Mapped[BankAccount] = relationship(lazy="joined")
    beneficiary: Mapped[Beneficiary | None] = relationship(lazy="joined")


class AuthEvent(UUIDPk, TenantOwned, Timestamped, Base):
    """Authentication activity. OTP *outcomes* only - OTP values are never accepted or stored."""

    __tablename__ = "auth_events"
    __table_args__ = (
        UniqueConstraint("organization_id", "external_event_id", name="uq_auth_events_event"),
        CheckConstraint("outcome IN ('success','failure')", name="outcome"),
        Index("ix_auth_events_account_time", "account_id", "occurred_at"),
        Index("ix_auth_events_org_time", "organization_id", "occurred_at"),
    )

    external_event_id: Mapped[str] = mapped_column(String(120), nullable=False)
    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bank_accounts.id", ondelete="CASCADE"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(30), nullable=False)
    outcome: Mapped[str] = mapped_column(String(10), nullable=False)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    device_id: Mapped[str | None] = mapped_column(String(200))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    location_city: Mapped[str | None] = mapped_column(String(80))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    simulation_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    scenario: Mapped[str | None] = mapped_column(String(60))
    sim_label: Mapped[str | None] = mapped_column(String(10))

    account: Mapped[BankAccount] = relationship(lazy="joined")


class EventIngestionLog(UUIDPk, TenantOwned, Base):
    """Idempotency ledger: one row per (organization, external_event_id)."""

    __tablename__ = "event_ingestion_logs"
    __table_args__ = (UniqueConstraint("organization_id", "external_event_id", name="uq_ingestion_event"),)

    external_event_id: Mapped[str] = mapped_column(String(120), nullable=False)
    event_kind: Mapped[str] = mapped_column(String(30), nullable=False)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="processed")
    result_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

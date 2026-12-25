from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import AwareDatetime, Field, IPvAnyAddress, field_validator, model_validator

from app.db.base import utcnow
from app.schemas.common import ApiInput, ApiModel

EventId = Annotated[str, Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9._:\-]+$")]
Channel = Literal["mobile", "web", "branch", "atm", "upi", "api"]
Money = Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=2)]


class _Event(ApiInput):
    external_event_id: EventId
    account_ref: str = Field(min_length=1, max_length=40)
    occurred_at: AwareDatetime

    @field_validator("occurred_at")
    @classmethod
    def _not_future(cls, value: datetime) -> datetime:
        if value > utcnow() + timedelta(minutes=5):
            raise ValueError("occurred_at is in the future")
        return value


class _AccessMixin(ApiInput):
    ip_address: IPvAnyAddress | None = None
    device_id: str | None = Field(default=None, max_length=200)
    location_city: str | None = Field(default=None, max_length=80)


class BeneficiaryIn(_Event):
    name: str = Field(min_length=1, max_length=200)
    bank_name: str = Field(min_length=1, max_length=120)
    ifsc: str = Field(pattern=r"^[A-Z]{4}0[A-Z0-9]{6}$")
    account_number_last4: str = Field(pattern=r"^\d{4}$", description="Only the last four digits are accepted")


class TransactionIn(_Event, _AccessMixin):
    amount: Money
    currency: str = Field(default="INR", pattern=r"^[A-Z]{3}$")
    channel: Channel
    txn_type: Literal["transfer", "payment", "withdrawal", "deposit"] = "transfer"
    status: Literal["completed", "pending", "failed", "reversed"] = "completed"
    beneficiary_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=300)


class AuthEventIn(_Event, _AccessMixin):
    """There is deliberately no field for an OTP or password value; unknown fields are rejected."""

    event_type: Literal["login", "otp_verification", "password_reset", "device_change"]
    outcome: Literal["success", "failure"]
    user_agent: str | None = Field(default=None, max_length=300)


class TransactionBatchIn(ApiInput):
    events: list[TransactionIn] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def _unique(self):
        ids = [e.external_event_id for e in self.events]
        if len(ids) != len(set(ids)):
            raise ValueError("external_event_id must be unique within a batch")
        return self


class RuleHitOut(ApiModel):
    rule_code: str
    rule_name: str
    factor: str
    strength: float
    contribution: float
    explanation: str
    details: dict[str, Any]


class FactorOut(ApiModel):
    factor: str
    label: str
    weight: int
    contribution: float


class AssessmentOut(ApiModel):
    id: uuid.UUID
    subject_type: str
    subject_id: uuid.UUID
    score: int
    level: str
    factors: list[FactorOut]
    hits: list[RuleHitOut]
    model_score: float | None
    engine_version: str
    created_at: datetime


class IngestOut(ApiModel):
    id: uuid.UUID
    external_event_id: str
    duplicate: bool
    risk_score: int | None = None
    risk_level: str | None = None
    alert_id: uuid.UUID | None = None


class AccountOut(ApiModel):
    id: uuid.UUID
    account_ref: str
    account_number_masked: str
    holder_name: str
    account_type: str
    branch_city: str
    status: str
    opened_at: datetime
    baseline: dict[str, Any]
    is_simulated: bool


class BeneficiaryOut(ApiModel):
    id: uuid.UUID
    name: str
    bank_name: str
    ifsc: str
    account_number_masked: str
    added_at: datetime
    is_simulated: bool


class TransactionRow(ApiModel):
    id: uuid.UUID
    external_event_id: str
    account_id: uuid.UUID
    account_ref: str
    holder_name: str
    beneficiary_name: str | None
    amount: Decimal
    currency: str
    channel: str
    txn_type: str
    status: str
    occurred_at: datetime
    is_simulated: bool
    risk_score: int | None
    risk_level: str | None


class AuthEventRow(ApiModel):
    id: uuid.UUID
    external_event_id: str
    account_id: uuid.UUID
    account_ref: str
    holder_name: str
    event_type: str
    outcome: str
    ip_address: str | None
    device_id: str | None
    user_agent: str | None
    location_city: str | None
    occurred_at: datetime
    is_simulated: bool
    risk_score: int | None
    risk_level: str | None


class AlertBrief(ApiModel):
    id: uuid.UUID
    reference: str
    title: str
    severity: str
    risk_score: int
    status: str
    created_at: datetime


class TransactionDetail(TransactionRow):
    ip_address: str | None
    device_id: str | None
    location_city: str | None
    description: str | None
    scenario: str | None
    account: AccountOut
    beneficiary: BeneficiaryOut | None
    assessment: AssessmentOut | None
    alerts: list[AlertBrief]
    recent_auth_events: list[AuthEventRow]


class AccountHistory(ApiModel):
    account: AccountOut
    transactions: list[TransactionRow]
    auth_events: list[AuthEventRow]
    beneficiaries: list[BeneficiaryOut]

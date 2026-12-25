from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TenantOwned, Timestamped, UUIDPk, utcnow


class DetectionRule(UUIDPk, TenantOwned, Base):
    __tablename__ = "detection_rules"
    __table_args__ = (UniqueConstraint("organization_id", "code", name="uq_detection_rules_code"),)

    code: Mapped[str] = mapped_column(String(10), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    factor: Mapped[str] = mapped_column(String(40), nullable=False)
    applies_to: Mapped[str] = mapped_column(String(30), nullable=False)  # transaction | auth_event | both
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    thresholds: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class RiskAssessment(UUIDPk, TenantOwned, Timestamped, Base):
    __tablename__ = "risk_assessments"
    __table_args__ = (
        UniqueConstraint("subject_type", "subject_id", name="uq_risk_assessments_subject"),
        CheckConstraint("total_score BETWEEN 0 AND 100", name="score_range"),
        CheckConstraint("level IN ('LOW','MEDIUM','HIGH','CRITICAL')", name="level"),
        Index("ix_risk_assessments_org_level", "organization_id", "level"),
        Index("ix_risk_assessments_org_created", "organization_id", "created_at"),
    )

    subject_type: Mapped[str] = mapped_column(String(20), nullable=False)  # transaction | auth_event
    subject_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bank_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    total_score: Mapped[int] = mapped_column(Integer, nullable=False)
    level: Mapped[str] = mapped_column(String(10), nullable=False)
    factor_contributions: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    weights_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    features: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    engine_version: Mapped[str] = mapped_column(String(20), nullable=False)
    model_score: Mapped[float | None] = mapped_column(Float)  # kept separate from the rule score
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    hits: Mapped[list[RuleHit]] = relationship(back_populates="assessment", lazy="selectin",
                                               cascade="all, delete-orphan")


class RuleHit(UUIDPk, TenantOwned, Timestamped, Base):
    __tablename__ = "rule_hits"
    __table_args__ = (Index("ix_rule_hits_org_rule", "organization_id", "rule_code"),)

    assessment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("risk_assessments.id", ondelete="CASCADE"), nullable=False, index=True)
    rule_code: Mapped[str] = mapped_column(String(10), nullable=False)
    factor: Mapped[str] = mapped_column(String(40), nullable=False)
    strength: Mapped[float] = mapped_column(Float, nullable=False)
    contribution: Mapped[float] = mapped_column(Float, nullable=False)  # 0 when absorbed by a stronger rule
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    assessment: Mapped[RiskAssessment] = relationship(back_populates="hits")


class ModelVersion(UUIDPk, TenantOwned, Timestamped, Base):
    __tablename__ = "model_versions"
    __table_args__ = (UniqueConstraint("organization_id", "algorithm", "version", name="uq_model_versions"),)

    algorithm: Mapped[str] = mapped_column(String(40), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    feature_names: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    training_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    artifact_path: Mapped[str] = mapped_column(String(400), nullable=False)
    artifact_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    trained_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))


class ModelPrediction(UUIDPk, TenantOwned, Timestamped, Base):
    __tablename__ = "model_predictions"

    model_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("model_versions.id", ondelete="CASCADE"), nullable=False, index=True)
    assessment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("risk_assessments.id", ondelete="CASCADE"), nullable=False, index=True)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    is_anomaly: Mapped[bool] = mapped_column(Boolean, nullable=False)

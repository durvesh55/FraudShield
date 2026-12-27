from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import Field, field_validator
from sqlalchemy import select

from app.api.deps import DbSession, Paging, Principal, require
from app.core.errors import NotFound
from app.core.permissions import P
from app.detection.rules.catalog import SPECS
from app.detection.scoring import DEFAULT_WEIGHTS, FACTOR_LABELS
from app.ml import training
from app.models import BankAccount, ModelPrediction, ModelVersion, RiskAssessment, Transaction
from app.repositories import analytics, network
from app.repositories import events as ev
from app.repositories.listing import page_out, paginate
from app.schemas.common import ApiInput, ApiModel, PageOut
from app.schemas.events import AssessmentOut
from app.services import backtest
from app.services import detection_config as cfg
from app.services.ranges import DateRange

rules = APIRouter(prefix="/detection-rules", tags=["detection-rules"])
fraud = APIRouter(prefix="/fraud", tags=["fraud"])

Read = Annotated[Principal, Depends(require(P.DETECTION_READ))]
Manage = Annotated[Principal, Depends(require(P.RULES_MANAGE))]
ManageMl = Annotated[Principal, Depends(require(P.ML_MANAGE))]


class ThresholdOut(ApiModel):
    key: str
    label: str
    unit: str
    value: float
    default: float
    minimum: float
    maximum: float


class RuleOut(ApiModel):
    code: str
    name: str
    description: str
    factor: str
    factor_label: str
    applies_to: str
    enabled: bool
    alert_always: bool
    thresholds: list[ThresholdOut]
    version: int
    updated_at: datetime


class RulePatch(ApiInput):
    enabled: bool | None = None
    alert_always: bool | None = None
    thresholds: dict[str, float] | None = None


def check_weights(v: dict[str, int]) -> dict[str, int]:
    if set(v) != set(DEFAULT_WEIGHTS):
        raise ValueError("Provide a weight for every factor")
    if sum(v.values()) != 100:
        raise ValueError("Weights must add up to 100")
    return v


class WeightsIn(ApiInput):
    weights: dict[str, Annotated[int, Field(ge=0, le=100)]]

    @field_validator("weights")
    @classmethod
    def _complete(cls, v):
        return check_weights(v)


class BacktestIn(ApiInput):
    """A proposed change. Anything left out keeps its current value."""

    days: int = Field(default=30, ge=1, le=90)
    rules: dict[str, RulePatch] = Field(default_factory=dict, max_length=len(SPECS))
    weights: dict[str, Annotated[int, Field(ge=0, le=100)]] | None = None
    alert_threshold: int | None = Field(default=None, ge=1, le=100)

    @field_validator("weights")
    @classmethod
    def _complete(cls, v):
        return v if v is None else check_weights(v)


class WeightOut(ApiModel):
    factor: str
    label: str
    weight: int
    default: int


def _rule(r) -> RuleOut:
    spec = SPECS[r.code]
    values = spec.defaults() | r.thresholds
    return RuleOut(
        code=r.code, name=r.name, description=r.description, factor=r.factor, factor_label=FACTOR_LABELS[r.factor],
        applies_to=r.applies_to, enabled=r.enabled, alert_always=bool(values["alert_always"]), version=r.version,
        updated_at=r.updated_at, thresholds=[ThresholdOut(
            key=t.key, label=t.label, unit=t.unit, value=values[t.key], default=t.default, minimum=t.minimum,
            maximum=t.maximum) for t in spec.thresholds])


@rules.get("", response_model=list[RuleOut])
async def list_rules(db: DbSession, who: Read):
    return [_rule(r) for r in await cfg.list_rules(db)]


def _weights(values: dict[str, int]) -> list[WeightOut]:
    return [WeightOut(factor=k, label=FACTOR_LABELS[k], weight=values[k], default=d)
            for k, d in DEFAULT_WEIGHTS.items()]


@rules.get("/weights", response_model=list[WeightOut])
async def get_weights(who: Read):
    return _weights(cfg.weights_of(who.organization))


@rules.put("/weights", response_model=list[WeightOut])
async def put_weights(body: WeightsIn, db: DbSession, who: Manage):
    return _weights(await cfg.update_weights(db, who, body.weights))


@rules.post("/backtest")
async def backtest_change(body: BacktestIn, db: DbSession, who: Manage) -> dict[str, Any]:
    """Replay recent events with a proposed change and compare it with today's settings. Saves nothing."""
    return await backtest.run(db, who, days=body.days, weights=body.weights, threshold=body.alert_threshold,
                              changes={k: v.model_dump() for k, v in body.rules.items()})


@rules.patch("/{code}", response_model=RuleOut)
async def patch_rule(code: str, body: RulePatch, db: DbSession, who: Manage):
    return _rule(await cfg.update_rule(db, who, code, enabled=body.enabled, thresholds=body.thresholds,
                                       alert_always=body.alert_always))


# -- analytics ---------------------------------------------------------------------------------
@fraud.get("/dashboard")
async def dashboard(db: DbSession, who: Annotated[Principal, Depends(require(P.DASHBOARD_READ))],
                    period: DateRange) -> dict[str, Any]:
    return await analytics.dashboard(db, *period, who.organization.timezone)


@fraud.get("/analytics")
async def detection_analytics(db: DbSession, who: Read, period: DateRange) -> dict[str, Any]:
    return await analytics.detection(db, *period, who.organization.timezone)


@fraud.get("/network")
async def fraud_network(db: DbSession, who: Read, period: DateRange) -> dict[str, Any]:
    """Groups of customers linked by a shared device, address or newly added payee."""
    return await network.groups(db, *period)


@fraud.get("/assessments/{assessment_id}", response_model=AssessmentOut)
async def assessment(assessment_id: uuid.UUID, db: DbSession, who: Read):
    ra = await db.scalar(select(RiskAssessment).where(RiskAssessment.id == assessment_id))
    if ra is None:
        raise NotFound("Assessment not found")
    return ev.assessment_out(ra)


# -- models ------------------------------------------------------------------------------------
class TrainIn(ApiInput):
    algorithm: Literal["isolation_forest", "logistic_regression"] = "isolation_forest"
    contamination: float = Field(default=0.05, ge=0.005, le=0.3)


class ModelOut(ApiModel):
    id: uuid.UUID
    algorithm: str
    version: int
    params: dict[str, Any]
    feature_names: list[str]
    training_rows: int
    metrics: dict[str, Any]
    artifact_sha256: str
    is_active: bool
    created_at: datetime


class PredictionOut(ApiModel):
    id: uuid.UUID
    transaction_id: uuid.UUID
    holder_name: str
    amount: str
    currency: str
    score: float
    is_anomaly: bool
    rule_score: int
    rule_level: str
    created_at: datetime


@fraud.get("/models", response_model=list[ModelOut])
async def list_models(db: DbSession, who: Read):
    return list(await db.scalars(select(ModelVersion).order_by(ModelVersion.created_at.desc()).limit(50)))


@fraud.post("/models/train", response_model=ModelOut, status_code=201)
async def train_model(body: TrainIn, db: DbSession, who: ManageMl):
    return await training.train(db, who.org_id, body.algorithm, body.contamination, who)


@fraud.post("/models/{model_id}/activate", response_model=ModelOut)
async def activate(model_id: uuid.UUID, db: DbSession, who: ManageMl):
    return await training.set_active(db, model_id, True, who)


@fraud.post("/models/{model_id}/deactivate", response_model=ModelOut)
async def deactivate(model_id: uuid.UUID, db: DbSession, who: ManageMl):
    return await training.set_active(db, model_id, False, who)


@fraud.get("/models/{model_id}/predictions", response_model=PageOut[PredictionOut])
async def predictions(model_id: uuid.UUID, db: DbSession, who: Read, page: Paging, anomalies_only: bool = False):
    await training.get(db, model_id)
    stmt = (select(ModelPrediction, RiskAssessment, Transaction, BankAccount.holder_name)
            .join(RiskAssessment, RiskAssessment.id == ModelPrediction.assessment_id)
            .join(Transaction, Transaction.id == RiskAssessment.subject_id)
            .join(BankAccount, BankAccount.id == Transaction.account_id)
            .where(ModelPrediction.model_version_id == model_id))
    if anomalies_only:
        stmt = stmt.where(ModelPrediction.is_anomaly.is_(True))
    # Only ids are needed for the count, and duplicate column names would break the subquery.
    ids = stmt.with_only_columns(ModelPrediction.id)
    _, total = await paginate(db, ids, page, [ModelPrediction.id])
    rows = (await db.execute(stmt.order_by(ModelPrediction.created_at.desc(), ModelPrediction.id)
                             .offset(page.offset).limit(page.page_size))).all()
    return page_out([PredictionOut(id=p.id, transaction_id=t.id, holder_name=h, amount=str(t.amount),
                                   currency=t.currency, score=p.score, is_anomaly=p.is_anomaly,
                                   rule_score=ra.total_score, rule_level=ra.level, created_at=p.created_at)
                     for p, ra, t, h in rows], total, page)

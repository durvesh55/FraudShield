"""Read queries for transactions, authentication events and accounts."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import Select, and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import contains_eager

from app.core.errors import NotFound
from app.detection.rules.catalog import SPECS
from app.detection.scoring import FACTOR_LABELS
from app.models import Alert, AlertEvent, AuthEvent, BankAccount, Beneficiary, RiskAssessment, Transaction
from app.repositories.listing import like
from app.schemas.events import (
    AccountHistory,
    AccountOut,
    AlertBrief,
    AssessmentOut,
    AuthEventRow,
    BeneficiaryOut,
    FactorOut,
    RuleHitOut,
    TransactionDetail,
    TransactionRow,
)


@dataclass(slots=True)
class EventFilter:
    q: str | None = None
    account_id: uuid.UUID | None = None
    level: list[str] | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None
    status: str | None = None
    channel: str | None = None
    min_amount: Decimal | None = None
    max_amount: Decimal | None = None
    event_type: str | None = None
    outcome: str | None = None
    suspicious: bool = False


def _risk_join(model, kind: str):
    return and_(RiskAssessment.subject_type == kind, RiskAssessment.subject_id == model.id)


def _common(stmt: Select, model, f: EventFilter) -> Select:
    if f.account_id:
        stmt = stmt.where(model.account_id == f.account_id)
    if f.level:
        stmt = stmt.where(RiskAssessment.level.in_(f.level))
    if f.date_from:
        stmt = stmt.where(model.occurred_at >= f.date_from)
    if f.date_to:
        stmt = stmt.where(model.occurred_at < f.date_to)
    if f.suspicious:
        stmt = stmt.where(RiskAssessment.total_score >= 30)
    return stmt


def transactions(f: EventFilter) -> Select:
    stmt = (select(Transaction, RiskAssessment.total_score, RiskAssessment.level)
            .join(Transaction.account).outerjoin(Transaction.beneficiary)
            .outerjoin(RiskAssessment, _risk_join(Transaction, "transaction"))
            .options(contains_eager(Transaction.account), contains_eager(Transaction.beneficiary)))
    stmt = _common(stmt, Transaction, f)
    if f.q:
        t = like(f.q)
        stmt = stmt.where(or_(Transaction.external_event_id.ilike(t, escape="\\"),
                              BankAccount.holder_name.ilike(t, escape="\\"),
                              BankAccount.account_ref.ilike(t, escape="\\"),
                              Beneficiary.name.ilike(t, escape="\\")))
    if f.status:
        stmt = stmt.where(Transaction.status == f.status)
    if f.channel:
        stmt = stmt.where(Transaction.channel == f.channel)
    if f.min_amount is not None:
        stmt = stmt.where(Transaction.amount >= f.min_amount)
    if f.max_amount is not None:
        stmt = stmt.where(Transaction.amount <= f.max_amount)
    return stmt


TXN_SORT = {"occurred_at": Transaction.occurred_at, "amount": Transaction.amount,
            "risk_score": RiskAssessment.total_score, "holder_name": BankAccount.holder_name}


def auth_events(f: EventFilter) -> Select:
    stmt = (select(AuthEvent, RiskAssessment.total_score, RiskAssessment.level)
            .join(AuthEvent.account).outerjoin(RiskAssessment, _risk_join(AuthEvent, "auth_event"))
            .options(contains_eager(AuthEvent.account)))
    stmt = _common(stmt, AuthEvent, f)
    if f.q:
        t = like(f.q)
        stmt = stmt.where(or_(AuthEvent.external_event_id.ilike(t, escape="\\"),
                              BankAccount.holder_name.ilike(t, escape="\\"),
                              BankAccount.account_ref.ilike(t, escape="\\"),
                              AuthEvent.ip_address.ilike(t, escape="\\"),
                              AuthEvent.device_id.ilike(t, escape="\\")))
    if f.event_type:
        stmt = stmt.where(AuthEvent.event_type == f.event_type)
    if f.outcome:
        stmt = stmt.where(AuthEvent.outcome == f.outcome)
    return stmt


AUTH_SORT = {"occurred_at": AuthEvent.occurred_at, "risk_score": RiskAssessment.total_score,
             "holder_name": BankAccount.holder_name}


def _txn_fields(t: Transaction, score: int | None, level: str | None) -> dict:
    return {"id": t.id, "external_event_id": t.external_event_id, "account_id": t.account_id,
            "account_ref": t.account.account_ref, "holder_name": t.account.holder_name,
            "beneficiary_name": t.beneficiary.name if t.beneficiary else None, "amount": t.amount,
            "currency": t.currency, "channel": t.channel, "txn_type": t.txn_type, "status": t.status,
            "occurred_at": t.occurred_at, "is_simulated": t.is_simulated, "risk_score": score,
            "risk_level": level}


def txn_row(row) -> TransactionRow:
    return TransactionRow(**_txn_fields(*row))


def auth_row(row) -> AuthEventRow:
    e, score, level = row
    return AuthEventRow(
        id=e.id, external_event_id=e.external_event_id, account_id=e.account_id,
        account_ref=e.account.account_ref, holder_name=e.account.holder_name, event_type=e.event_type,
        outcome=e.outcome, ip_address=e.ip_address, device_id=e.device_id, user_agent=e.user_agent,
        location_city=e.location_city, occurred_at=e.occurred_at, is_simulated=e.is_simulated,
        risk_score=score, risk_level=level)


def assessment_out(ra: RiskAssessment) -> AssessmentOut:
    return AssessmentOut(
        id=ra.id, subject_type=ra.subject_type, subject_id=ra.subject_id, score=ra.total_score, level=ra.level,
        factors=[FactorOut(factor=k, label=FACTOR_LABELS.get(k, k), weight=w,
                           contribution=ra.factor_contributions.get(k, 0.0))
                 for k, w in ra.weights_snapshot.items()],
        hits=[RuleHitOut(rule_code=h.rule_code, rule_name=SPECS[h.rule_code].name, factor=h.factor,
                         strength=h.strength, contribution=h.contribution, explanation=h.explanation,
                         details=h.details) for h in sorted(ra.hits, key=lambda h: (-h.contribution, h.rule_code))],
        model_score=ra.model_score, engine_version=ra.engine_version, created_at=ra.created_at)


async def assessment_for(db: AsyncSession, subject_id: uuid.UUID) -> RiskAssessment | None:
    return await db.scalar(select(RiskAssessment).where(RiskAssessment.subject_id == subject_id))


async def alerts_for(db: AsyncSession, subject_id: uuid.UUID) -> list[AlertBrief]:
    rows = await db.scalars(select(Alert).join(AlertEvent, AlertEvent.alert_id == Alert.id)
                            .where(AlertEvent.subject_id == subject_id).order_by(Alert.created_at.desc()))
    return [AlertBrief.model_validate(a) for a in rows]


async def transaction_detail(db: AsyncSession, txn_id: uuid.UUID) -> TransactionDetail:
    row = (await db.execute(transactions(EventFilter()).where(Transaction.id == txn_id))).one_or_none()
    if row is None:
        raise NotFound("Transaction not found")
    t, score, level = row
    ra = await assessment_for(db, t.id)
    recent = (await db.execute(auth_events(EventFilter(
        account_id=t.account_id, date_from=t.occurred_at - timedelta(hours=24),
        date_to=t.occurred_at + timedelta(minutes=1))).order_by(AuthEvent.occurred_at.desc()).limit(20))).all()
    return TransactionDetail(
        **_txn_fields(t, score, level), ip_address=t.ip_address, device_id=t.device_id,
        location_city=t.location_city, description=t.description, scenario=t.scenario,
        account=AccountOut.model_validate(t.account),
        beneficiary=BeneficiaryOut.model_validate(t.beneficiary) if t.beneficiary else None,
        assessment=assessment_out(ra) if ra else None, alerts=await alerts_for(db, t.id),
        recent_auth_events=[auth_row(r) for r in recent])


async def account_history(db: AsyncSession, account_id: uuid.UUID, limit: int) -> AccountHistory:
    account = await db.scalar(select(BankAccount).where(BankAccount.id == account_id))
    if account is None:
        raise NotFound("Account not found")
    f = EventFilter(account_id=account_id)
    txns = await db.execute(transactions(f).order_by(Transaction.occurred_at.desc()).limit(limit))
    auths = await db.execute(auth_events(f).order_by(AuthEvent.occurred_at.desc()).limit(limit))
    bens = await db.scalars(select(Beneficiary).where(Beneficiary.account_id == account_id)
                            .order_by(Beneficiary.added_at.desc()).limit(50))
    return AccountHistory(account=AccountOut.model_validate(account), transactions=[txn_row(r) for r in txns],
                          auth_events=[auth_row(r) for r in auths],
                          beneficiaries=[BeneficiaryOut.model_validate(b) for b in bens])

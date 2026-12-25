from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import AwareDatetime

from app.api.deps import DbSession, Paging, Principal, require
from app.core import rate_limit
from app.core.config import get_settings
from app.core.permissions import P
from app.models import AuthEvent, BankAccount, Transaction
from app.repositories import analytics
from app.repositories import events as repo
from app.repositories.listing import like, ordering, page_out, paginate
from app.schemas.cases import Severity
from app.schemas.common import PageOut
from app.schemas.events import (
    AccountHistory,
    AccountOut,
    AuthEventIn,
    AuthEventRow,
    BeneficiaryIn,
    IngestOut,
    TransactionBatchIn,
    TransactionDetail,
    TransactionIn,
    TransactionRow,
)
from app.services import audit
from app.services.ingestion import Ingestor
from app.services.ranges import DateRange

transactions = APIRouter(prefix="/transactions", tags=["transactions"])
auth_events = APIRouter(prefix="/auth-events", tags=["auth-events"])

ReadTxn = Annotated[Principal, Depends(require(P.TRANSACTIONS_READ))]
ReadAuth = Annotated[Principal, Depends(require(P.AUTH_EVENTS_READ))]


async def ingest_principal(who: Annotated[Principal, Depends(require(P.EVENTS_INGEST))]) -> Principal:
    await rate_limit.hit("ingest", str(who.org_id), get_settings().ingest_rate_per_minute)
    return who


Ingest = Annotated[Principal, Depends(ingest_principal)]
Query_ = Annotated[str | None, Query(max_length=100)]


def _status(response: Response, out: IngestOut) -> IngestOut:
    response.status_code = 200 if out.duplicate else 201
    return out


@transactions.post("", response_model=IngestOut, status_code=201, summary="Ingest one transaction (idempotent)")
async def ingest_transaction(body: TransactionIn, response: Response, db: DbSession, who: Ingest):
    """Replaying the same `external_event_id` and payload returns the original result with 200.
    The same id with a different payload returns 409."""
    out = await (await Ingestor.create(db, who.organization)).transaction(body)
    await db.commit()
    return _status(response, out)


@transactions.post("/batch", response_model=list[IngestOut], summary="Ingest up to 200 transactions atomically")
async def ingest_batch(body: TransactionBatchIn, db: DbSession, who: Ingest):
    ingestor = await Ingestor.create(db, who.organization)
    out = [await ingestor.transaction(e) for e in sorted(body.events, key=lambda e: e.occurred_at)]
    await db.commit()
    return out


@transactions.post("/beneficiaries", response_model=IngestOut, status_code=201,
                   summary="Ingest a beneficiary addition (idempotent)")
async def ingest_beneficiary(body: BeneficiaryIn, response: Response, db: DbSession, who: Ingest):
    out = await (await Ingestor.create(db, who.organization)).beneficiary(body)
    await db.commit()
    return _status(response, out)


@transactions.get("", response_model=PageOut[TransactionRow])
async def list_transactions(
    db: DbSession, who: ReadTxn, page: Paging, q: Query_ = None,
    level: Annotated[list[Severity] | None, Query()] = None,
    status: Literal["completed", "pending", "failed", "reversed"] | None = None,
    channel: Literal["mobile", "web", "branch", "atm", "upi", "api"] | None = None,
    account_id: uuid.UUID | None = None, min_amount: Annotated[Decimal | None, Query(ge=0)] = None,
    max_amount: Annotated[Decimal | None, Query(ge=0)] = None, date_from: AwareDatetime | None = None,
    date_to: AwareDatetime | None = None, suspicious: bool = False, sort: str = "-occurred_at",
):
    f = repo.EventFilter(q=q, level=level, status=status, channel=channel, account_id=account_id,
                         min_amount=min_amount, max_amount=max_amount, date_from=date_from, date_to=date_to,
                         suspicious=suspicious)
    rows, total = await paginate(db, repo.transactions(f), page, ordering(sort, repo.TXN_SORT, Transaction.id))
    return page_out([repo.txn_row(r) for r in rows], total, page)


@transactions.get("/accounts", response_model=PageOut[AccountOut])
async def list_accounts(db: DbSession, who: ReadTxn, page: Paging, q: Query_ = None):
    from sqlalchemy import or_, select

    stmt = select(BankAccount)
    if q:
        stmt = stmt.where(or_(BankAccount.holder_name.ilike(like(q), escape="\\"),
                              BankAccount.account_ref.ilike(like(q), escape="\\")))
    rows, total = await paginate(db, stmt, page, [BankAccount.account_ref])
    return page_out([r[0] for r in rows], total, page)


@transactions.get("/accounts/{account_id}/history", response_model=AccountHistory)
async def account_history(account_id: uuid.UUID, db: DbSession, who: ReadTxn,
                          limit: Annotated[int, Query(ge=1, le=100)] = 25):
    return await repo.account_history(db, account_id, limit)


@transactions.get("/{transaction_id}", response_model=TransactionDetail)
async def get_transaction(transaction_id: uuid.UUID, db: DbSession, who: ReadTxn):
    out = await repo.transaction_detail(db, transaction_id)
    if who.organization.settings.get("audit_reads"):
        await audit.by(db, who, "transaction.viewed", "transaction", transaction_id)
        await db.commit()
    return out


@auth_events.post("", response_model=IngestOut, status_code=201,
                  summary="Ingest one authentication event (idempotent)")
async def ingest_auth_event(body: AuthEventIn, response: Response, db: DbSession, who: Ingest):
    """OTP events carry the outcome only. A body containing an OTP value is rejected."""
    out = await (await Ingestor.create(db, who.organization)).auth_event(body)
    await db.commit()
    return _status(response, out)


@auth_events.get("", response_model=PageOut[AuthEventRow])
async def list_auth_events(
    db: DbSession, who: ReadAuth, page: Paging, q: Query_ = None,
    event_type: Literal["login", "otp_verification", "password_reset", "device_change"] | None = None,
    outcome: Literal["success", "failure"] | None = None, account_id: uuid.UUID | None = None,
    level: Annotated[list[Severity] | None, Query()] = None, date_from: AwareDatetime | None = None,
    date_to: AwareDatetime | None = None, sort: str = "-occurred_at",
):
    f = repo.EventFilter(q=q, event_type=event_type, outcome=outcome, account_id=account_id, level=level,
                         date_from=date_from, date_to=date_to)
    rows, total = await paginate(db, repo.auth_events(f), page, ordering(sort, repo.AUTH_SORT, AuthEvent.id))
    return page_out([repo.auth_row(r) for r in rows], total, page)


@auth_events.get("/stats")
async def auth_stats(db: DbSession, who: ReadAuth, period: DateRange):
    return await analytics.authentication(db, *period, who.organization.timezone)


@auth_events.get("/sessions/suspicious")
async def suspicious(db: DbSession, who: ReadAuth, period: DateRange,
                     limit: Annotated[int, Query(ge=1, le=100)] = 20):
    return await analytics.suspicious_sessions(db, *period, limit)



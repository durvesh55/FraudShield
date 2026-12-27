from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, select, text, union_all, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Principal
from app.core.errors import AppError, Conflict, NotFound
from app.db.base import utcnow
from app.models import (
    AccountDevice,
    Alert,
    AlertEvent,
    AuthEvent,
    BankAccount,
    Beneficiary,
    EventIngestionLog,
    IncidentAlert,
    RiskAssessment,
    SimulationRun,
    Transaction,
)
from app.services import audit
from app.simulator import runner
from app.simulator.scenarios import BY_CODE, generate


async def start(db: AsyncSession, who: Principal, *, scenario: str, account_id: uuid.UUID, amount: float | None,
                events_per_minute: int, seed: int) -> SimulationRun:
    if scenario not in BY_CODE:
        raise AppError("Unknown scenario", code="unknown_scenario", status_code=422)
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('sim:' || :org, 0))"),
                     {"org": str(who.org_id)})
    await runner.expire_stale(db)
    if await db.scalar(select(SimulationRun.id).where(SimulationRun.status == "running").limit(1)):
        raise Conflict("A simulation is already running. Stop it first", code="simulation_running")
    account = await db.scalar(select(BankAccount).where(BankAccount.id == account_id))
    if account is None:
        raise NotFound("Account not found")
    if not account.is_simulated:
        raise AppError("Simulations can only use synthetic accounts", code="not_synthetic", status_code=422)
    needed = BY_CODE[scenario].accounts
    if needed > 1 and not await runner.companions(db, scenario, account, seed):
        raise AppError(f"This scenario needs {needed} synthetic accounts", code="too_few_accounts", status_code=422)
    run = SimulationRun(
        id=uuid.uuid4(), organization_id=who.org_id, scenario=scenario, seed=seed, status="running",
        params={"account_id": str(account.id), "account_ref": account.account_ref, "amount": amount,
                "holder_name": account.holder_name, "events_per_minute": events_per_minute},
        events_total=len(generate(scenario, account.account_ref, seed, amount, "count")),
        started_by=who.user_id, started_at=utcnow(), heartbeat_at=utcnow())
    db.add(run)
    await db.flush()
    await audit.by(db, who, "simulator.started", "simulation_run", run.id, scenario=scenario, seed=seed,
                   account=account.account_ref, amount=amount)
    await db.commit()
    runner.launch(who.org_id, run.id)
    return run


async def stop(db: AsyncSession, who: Principal, run_id: uuid.UUID) -> SimulationRun:
    run = await get(db, run_id)
    stopped = await db.scalar(update(SimulationRun).where(SimulationRun.id == run_id,
                                                          SimulationRun.status == "running")
                              .values(status="stopped", finished_at=utcnow()).returning(SimulationRun.id))
    if stopped is None:
        raise Conflict("This simulation is not running", code="not_running")
    await audit.by(db, who, "simulator.stopped", "simulation_run", run_id)
    await db.commit()
    await db.refresh(run)
    return run


async def get(db: AsyncSession, run_id: uuid.UUID) -> SimulationRun:
    run = await db.scalar(select(SimulationRun).where(SimulationRun.id == run_id)
                          .execution_options(populate_existing=True))
    if run is None:
        raise NotFound("Simulation not found")
    return run


async def recent(db: AsyncSession, limit: int) -> list[SimulationRun]:
    await runner.expire_stale(db)
    await db.commit()
    return list(await db.scalars(select(SimulationRun).order_by(SimulationRun.created_at.desc()).limit(limit)))


async def run_events(db: AsyncSession, run_id: uuid.UUID) -> list[dict[str, Any]]:
    """Everything a run has produced so far, in simulated order."""
    out: list[dict[str, Any]] = []

    def add(kind: str, row, title: str, at: datetime, extra: dict[str, Any], ra=None, alert=None) -> None:
        out.append({"id": str(row.id), "kind": kind, "external_event_id": row.external_event_id, "title": title,
                    "occurred_at": at, "label": "SIMULATED", "risk_score": ra.total_score if ra else None,
                    "risk_level": ra.level if ra else None,
                    "rules": [h.rule_code for h in ra.hits] if ra else [],
                    "alert_id": str(alert) if alert else None, **extra})

    for model, kind in ((Transaction, "transaction"), (AuthEvent, "auth_event")):
        rows = await db.execute(select(model, RiskAssessment, AlertEvent.alert_id)
                                .outerjoin(RiskAssessment, RiskAssessment.subject_id == model.id)
                                .outerjoin(AlertEvent, AlertEvent.subject_id == model.id)
                                .where(model.simulation_run_id == run_id))
        for row, ra, alert in rows:
            if kind == "transaction":
                add(kind, row, f"{row.txn_type.capitalize()} · {row.description}", row.occurred_at,
                    {"amount": str(row.amount), "currency": row.currency}, ra, alert)
            else:
                add(kind, row, f"{row.event_type.replace('_', ' ').capitalize()} {row.outcome}", row.occurred_at,
                    {"outcome": row.outcome}, ra, alert)
    for ben in await db.scalars(select(Beneficiary).where(Beneficiary.simulation_run_id == run_id)):
        add("beneficiary", ben, f"Beneficiary added · {ben.name}", ben.added_at, {})
    return sorted(out, key=lambda e: e["external_event_id"])


async def reset(db: AsyncSession, who: Principal) -> dict[str, int]:
    """Remove everything simulation runs created, except events tied to an incident (case records
    must survive). Seeded background history is not touched."""
    if await db.scalar(select(SimulationRun.id).where(SimulationRun.status == "running").limit(1)):
        raise Conflict("Stop the running simulation before resetting", code="simulation_running")
    kept_alerts = select(IncidentAlert.alert_id)
    kept_subjects = select(AlertEvent.subject_id).where(AlertEvent.alert_id.in_(kept_alerts))
    from_runs = union_all(
        select(Transaction.id).where(Transaction.simulation_run_id.is_not(None)),
        select(AuthEvent.id).where(AuthEvent.simulation_run_id.is_not(None))).subquery()
    doomed = select(from_runs.c.id).where(from_runs.c.id.not_in(kept_subjects))
    ids = list(await db.scalars(doomed))

    touched = list(await db.scalars(select(AlertEvent.alert_id).where(AlertEvent.subject_id.in_(ids)).distinct()))
    await db.execute(delete(AlertEvent).where(AlertEvent.subject_id.in_(ids)))
    await db.execute(delete(RiskAssessment).where(RiskAssessment.subject_id.in_(ids)))
    await db.execute(delete(EventIngestionLog).where(EventIngestionLog.result_id.in_(ids)))
    n_txn = (await db.execute(delete(Transaction).where(Transaction.id.in_(ids)))).rowcount
    n_auth = (await db.execute(delete(AuthEvent).where(AuthEvent.id.in_(ids)))).rowcount

    n_alerts = 0
    for alert in await db.scalars(select(Alert).where(Alert.id.in_(touched))):
        remaining = (await db.scalars(select(RiskAssessment).join(
            AlertEvent, AlertEvent.assessment_id == RiskAssessment.id).where(AlertEvent.alert_id == alert.id))).all()
        if not remaining:
            await db.delete(alert)
            n_alerts += 1
            continue
        # An older alert had absorbed simulated events: restore it to what is left.
        top = max(remaining, key=lambda r: r.total_score)
        alert.event_count, alert.risk_score = len(remaining), top.total_score
        alert.severity = "MEDIUM" if top.level == "LOW" else top.level
        alert.triggered_rules = sorted({h.rule_code for r in remaining for h in r.hits})
        alert.updated_at = utcnow()

    in_use = select(Transaction.beneficiary_id).where(Transaction.beneficiary_id.is_not(None))
    unused = list(await db.scalars(select(Beneficiary.id).where(
        Beneficiary.simulation_run_id.is_not(None), Beneficiary.id.not_in(in_use))))
    await db.execute(delete(EventIngestionLog).where(EventIngestionLog.result_id.in_(unused)))
    await db.execute(delete(Beneficiary).where(Beneficiary.id.in_(unused)))
    await db.execute(delete(AccountDevice).where(AccountDevice.simulation_run_id.is_not(None)))
    used_runs = union_all(select(Transaction.simulation_run_id).where(Transaction.simulation_run_id.is_not(None)),
                          select(AuthEvent.simulation_run_id).where(AuthEvent.simulation_run_id.is_not(None)))
    await db.execute(delete(SimulationRun).where(SimulationRun.id.not_in(used_runs)))
    kept = await db.scalar(select(func.count()).select_from(from_runs)) or 0
    summary = {"transactions": n_txn, "auth_events": n_auth, "alerts": n_alerts, "kept_for_incidents": kept}
    await audit.by(db, who, "simulator.reset", "organization", who.org_id, **summary)
    await db.commit()
    return summary

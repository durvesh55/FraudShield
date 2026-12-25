"""Plays a scenario through the real ingestion pipeline, one committed event at a time."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.base import utcnow
from app.db.session import tenant_session
from app.models import BankAccount, Beneficiary, Organization, SimulationRun
from app.schemas.events import AuthEventIn, BeneficiaryIn, IngestOut, TransactionIn
from app.services.ingestion import Ingestor, Provenance
from app.simulator.scenarios import BY_CODE, SimEvent, generate

log = get_logger("fraudshield.simulator")
STALE_AFTER = timedelta(seconds=60)
_tasks: dict[uuid.UUID, asyncio.Task] = {}


def simulated_start(code: str, span_seconds: float, tz: str, now: datetime) -> datetime:
    """Most recent past occurrence of the scenario's hour. Timing rules then give the same result
    whatever time of day the simulation is started."""
    local = now.astimezone(ZoneInfo(tz))
    start = local.replace(hour=BY_CODE[code].start_hour, minute=10, second=0, microsecond=0)
    while start + timedelta(seconds=span_seconds) > local:  # a late scenario can need two steps after midnight
        start -= timedelta(days=1)
    return start


class Player:
    """Turns SimEvents into validated API payloads, resolving beneficiary references."""

    def __init__(self, db: AsyncSession, ingestor: Ingestor, account: BankAccount, prefix: str,
                 prov: Provenance) -> None:
        self.db, self.ingestor, self.account, self.prefix, self.prov = db, ingestor, account, prefix, prov
        self.refs: dict[str, uuid.UUID] = {}
        self.known: uuid.UUID | None = None
        self.n = 0

    async def _known(self, before: datetime) -> uuid.UUID | None:
        if self.known is None:
            self.known = await self.db.scalar(select(Beneficiary.id).where(
                Beneficiary.account_id == self.account.id, Beneficiary.simulation_run_id.is_(None),
                Beneficiary.added_at < before - timedelta(days=2)).order_by(Beneficiary.added_at).limit(1))
        return self.known

    async def play(self, e: SimEvent, at: datetime) -> IngestOut:
        self.n += 1
        base = {"external_event_id": f"{self.prefix}-{self.n:03d}", "account_ref": self.account.account_ref,
                "occurred_at": at, **e.data}
        prov = Provenance(self.prov.is_simulated, self.prov.run_id, self.prov.scenario, e.label)
        if e.kind == "auth_event":
            return await self.ingestor.auth_event(AuthEventIn(**base), prov)
        if e.kind == "beneficiary":
            out = await self.ingestor.beneficiary(BeneficiaryIn(**base), prov)
            if e.creates:
                self.refs[e.creates] = out.id
            return out
        target = await self._known(at) if e.beneficiary == "known" else self.refs.get(e.beneficiary or "")
        return await self.ingestor.transaction(TransactionIn(**base, beneficiary_id=target), prov)


async def _finish(org_id: uuid.UUID, run_id: uuid.UUID, status: str, error: str | None = None) -> None:
    async with tenant_session(org_id) as db:
        await db.execute(update(SimulationRun).where(SimulationRun.id == run_id, SimulationRun.status == "running")
                         .values(status=status, finished_at=utcnow(), error=error))
        await db.commit()


async def execute(org_id: uuid.UUID, run_id: uuid.UUID) -> None:
    try:
        async with tenant_session(org_id) as db:
            run = await db.scalar(select(SimulationRun).where(SimulationRun.id == run_id))
            org = await db.scalar(select(Organization).where(Organization.id == org_id))
            p = run.params
            account = await db.scalar(select(BankAccount).where(BankAccount.id == uuid.UUID(p["account_id"])))
            events = generate(run.scenario, account.account_ref, run.seed, p.get("amount"), str(run.id))
            start = simulated_start(run.scenario, events[-1].offset, org.timezone, utcnow())
            player = Player(db, await Ingestor.create(db, org), account, f"sim-{run.id.hex[:12]}",
                            Provenance(True, run.id, run.scenario))
            delay = 60 / p["events_per_minute"]
            alerts: set[uuid.UUID] = set()
            for i, e in enumerate(events, 1):
                out = await player.play(e, start + timedelta(seconds=e.offset))
                if out.alert_id:
                    alerts.add(out.alert_id)
                # The status condition makes Stop win any race with this update.
                alive = await db.scalar(
                    update(SimulationRun).where(SimulationRun.id == run_id, SimulationRun.status == "running")
                    .values(events_generated=i, alerts_generated=len(alerts), heartbeat_at=utcnow())
                    .returning(SimulationRun.id))
                if alive is None:
                    await db.rollback()
                    return
                await db.commit()
                if i < len(events):
                    await asyncio.sleep(delay)
        await _finish(org_id, run_id, "completed")
    except asyncio.CancelledError:
        await asyncio.shield(_finish(org_id, run_id, "stopped", "Server shut down"))
        raise
    except Exception:
        log.exception("simulation failed")
        await _finish(org_id, run_id, "failed", "The simulation stopped because of an internal error")


def launch(org_id: uuid.UUID, run_id: uuid.UUID) -> None:
    task = asyncio.create_task(execute(org_id, run_id), name=f"sim-{run_id}")
    _tasks[run_id] = task
    task.add_done_callback(lambda _: _tasks.pop(run_id, None))


async def shutdown() -> None:
    tasks = list(_tasks.values())
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


async def expire_stale(db: AsyncSession) -> None:
    """A run whose process died stops sending heartbeats; mark it failed instead of 'running' forever."""
    await db.execute(update(SimulationRun).where(
        SimulationRun.status == "running",
        func.coalesce(SimulationRun.heartbeat_at, SimulationRun.created_at) < utcnow() - STALE_AFTER)
        .values(status="failed", finished_at=utcnow(), error="The server restarted during this run"))

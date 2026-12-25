from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import Field

from app.api.deps import DbSession, Principal, require
from app.core.permissions import P
from app.db.session import tenant_session
from app.schemas.common import ApiInput, ApiModel
from app.services import simulation as svc
from app.simulator.scenarios import SCENARIOS

router = APIRouter(prefix="/simulator", tags=["simulator"])
Run = Annotated[Principal, Depends(require(P.SIMULATOR_RUN))]


class ScenarioOut(ApiModel):
    code: str
    name: str
    description: str
    expected: str
    default_amount: float
    uses_amount: bool
    is_attack: bool


class RunIn(ApiInput):
    scenario: str = Field(max_length=60)
    account_id: uuid.UUID
    amount: float | None = Field(default=None, gt=0, le=100_000_000)
    events_per_minute: int = Field(default=60, ge=6, le=600)
    seed: int = Field(default=42, ge=0, le=2_147_483_647)


class RunOut(ApiModel):
    id: uuid.UUID
    scenario: str
    seed: int
    params: dict[str, Any]
    status: str
    events_total: int
    events_generated: int
    alerts_generated: int
    created_at: datetime
    finished_at: datetime | None
    error: str | None


@router.get("/scenarios", response_model=list[ScenarioOut])
async def scenarios(who: Run):
    return [ScenarioOut.model_validate(s) for s in SCENARIOS]


@router.post("/runs", response_model=RunOut, status_code=201)
async def start(body: RunIn, db: DbSession, who: Run):
    return await svc.start(db, who, scenario=body.scenario, account_id=body.account_id, amount=body.amount,
                           events_per_minute=body.events_per_minute, seed=body.seed)


@router.get("/runs", response_model=list[RunOut])
async def runs(db: DbSession, who: Run, limit: Annotated[int, Query(ge=1, le=50)] = 10):
    return await svc.recent(db, limit)


@router.get("/runs/{run_id}")
async def run_detail(run_id: uuid.UUID, db: DbSession, who: Run) -> dict[str, Any]:
    run = await svc.get(db, run_id)
    return {"run": RunOut.model_validate(run), "events": await svc.run_events(db, run_id)}


@router.post("/runs/{run_id}/stop", response_model=RunOut)
async def stop(run_id: uuid.UUID, db: DbSession, who: Run):
    return await svc.stop(db, who, run_id)


@router.post("/reset")
async def reset(db: DbSession, who: Run) -> dict[str, int]:
    return await svc.reset(db, who)


@router.get("/runs/{run_id}/stream", summary="Live events (Server-Sent Events)")
async def stream(run_id: uuid.UUID, db: DbSession, who: Run) -> StreamingResponse:
    await svc.get(db, run_id)  # 404 before the stream starts
    org_id = who.org_id
    await db.close()  # do not hold a pooled connection for the life of the stream

    async def feed():
        sent: set[str] = set()
        while True:
            async with tenant_session(org_id) as session:
                run = await svc.get(session, run_id)
                events = await svc.run_events(session, run_id)
            for e in events:
                if e["id"] not in sent:
                    sent.add(e["id"])
                    yield f"event: item\ndata: {json.dumps(e, default=str)}\n\n"
            yield f"event: run\ndata: {RunOut.model_validate(run).model_dump_json()}\n\n"
            if run.status != "running":
                return
            await asyncio.sleep(0.5)

    return StreamingResponse(feed(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

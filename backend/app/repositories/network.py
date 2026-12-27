"""Finds customers linked by a shared device, address or newly added payee.

Rules judge one account at a time, so a ring that keeps each transfer small stays quiet. Here
customers and the things they share form a graph, and each connected part is one group.
"""

from __future__ import annotations

import hashlib
import uuid
from collections import defaultdict
from datetime import datetime
from typing import Any

from sqlalchemy import and_, distinct, func, literal, or_, select, tuple_, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Alert,
    AlertEvent,
    AuthEvent,
    BankAccount,
    Beneficiary,
    IncidentAlert,
    RiskAssessment,
    Transaction,
)

# Something used by more customers than this is shared infrastructure (branch Wi-Fi, a mobile carrier's
# gateway, a utility company), not evidence of a ring. It is left out and counted instead.
HUB_LIMIT = 25
MAX_GROUPS = 25
MAX_TRANSFERS = 50


def _uses(a: datetime, b: datetime):
    """One row per account and shared thing: (kind, value, account, events, failures, first, last)."""
    parts = []
    for model in (Transaction, AuthEvent):
        failed = (func.count().filter(AuthEvent.outcome == "failure") if model is AuthEvent else literal(0))
        for kind, col in (("device", model.device_id), ("ip", model.ip_address)):
            parts.append(select(literal(kind).label("kind"), col.label("value"), model.account_id.label("account"),
                                func.count().label("events"), failed.label("failures"),
                                func.min(model.occurred_at).label("first"), func.max(model.occurred_at).label("last"))
                         .where(col.is_not(None), model.occurred_at >= a, model.occurred_at < b)
                         .group_by(col, model.account_id))
    rows = union_all(*parts).subquery()
    return (select(rows.c.kind, rows.c.value, rows.c.account, func.sum(rows.c.events).label("events"),
                   func.sum(rows.c.failures).label("failures"), func.min(rows.c.first).label("first"),
                   func.max(rows.c.last).label("last"))
            .group_by(rows.c.kind, rows.c.value, rows.c.account).cte("uses"))


PAYEE = (Beneficiary.name, Beneficiary.ifsc, Beneficiary.account_number_masked)


async def _links(db: AsyncSession, a: datetime, b: datetime) -> tuple[list[dict[str, Any]], int]:
    """Edges between customers and what they share, plus how many over-shared things were left out."""
    uses = _uses(a, b)
    many = (select(uses.c.kind, uses.c.value, func.count().label("n")).group_by(uses.c.kind, uses.c.value)
            .having(func.count() > 1).subquery())
    rows = (await db.execute(
        select(uses, many.c.n).join(many, and_(many.c.kind == uses.c.kind, many.c.value == uses.c.value)))).all()
    links = [{"key": (r.kind, r.value), "account": r.account, "events": int(r.events), "failures": int(r.failures),
              "amount": 0.0, "first": r.first, "last": r.last, "n": r.n} for r in rows]

    # Only payees that several customers ADDED in this period: long-standing common payees are normal.
    fresh = and_(Beneficiary.added_at >= a, Beneficiary.added_at < b)
    shared = (select(*PAYEE, func.count(distinct(Beneficiary.account_id)).label("n")).where(fresh)
              .group_by(*PAYEE).having(func.count(distinct(Beneficiary.account_id)) > 1).subquery())
    rows = (await db.execute(
        select(*PAYEE, Beneficiary.account_id, func.count(Transaction.id).label("events"),
               func.coalesce(func.sum(Transaction.amount), 0).label("amount"),
               func.min(Beneficiary.added_at).label("first"),
               func.max(func.coalesce(Transaction.occurred_at, Beneficiary.added_at)).label("last"),
               func.max(shared.c.n).label("n"))
        .join(shared, and_(*[shared.c[c.key] == c for c in PAYEE]))
        .outerjoin(Transaction, and_(Transaction.beneficiary_id == Beneficiary.id, Transaction.occurred_at >= a,
                                     Transaction.occurred_at < b))
        .where(fresh).group_by(*PAYEE, Beneficiary.account_id))).all()
    links += [{"key": ("payee", (r.name, r.ifsc, r.account_number_masked)), "account": r.account_id,
               "events": r.events, "failures": 0, "amount": float(r.amount), "first": r.first, "last": r.last,
               "n": r.n} for r in rows]
    hubs = {x["key"] for x in links if x["n"] > HUB_LIMIT}
    return [x for x in links if x["key"] not in hubs], len(hubs)


def _components(links: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    parent: dict[Any, Any] = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for x in links:
        parent[find(x["account"])] = find(x["key"])
    groups = defaultdict(list)
    for x in links:
        groups[find(x["account"])].append(x)
    return list(groups.values())


def _node_id(key: tuple[str, Any]) -> str:
    return hashlib.sha256(repr(key).encode()).hexdigest()[:12]


async def _transfers(db: AsyncSession, group: list[dict[str, Any]], a: datetime, b: datetime):
    """Payments made through anything the group shares."""
    keys = defaultdict(set)
    for x in group:
        keys[x["key"][0]].add(x["key"][1])
    through = []
    if keys["device"]:
        through.append(Transaction.device_id.in_(keys["device"]))
    if keys["ip"]:
        through.append(Transaction.ip_address.in_(keys["ip"]))
    if keys["payee"]:
        through.append(tuple_(*PAYEE).in_(keys["payee"]))
    alerted = select(AlertEvent.subject_id).where(AlertEvent.subject_type == "transaction")
    where = and_(Transaction.account_id.in_({x["account"] for x in group}), or_(*through),
                 Transaction.occurred_at >= a, Transaction.occurred_at < b)
    source = (select(Transaction.id, Transaction.account_id, Transaction.amount, Transaction.currency,
                     Transaction.occurred_at, Transaction.is_simulated, RiskAssessment.total_score,
                     RiskAssessment.level, Transaction.id.in_(alerted).label("alerted"))
              .outerjoin(Beneficiary, Beneficiary.id == Transaction.beneficiary_id)
              .outerjoin(RiskAssessment, and_(RiskAssessment.subject_type == "transaction",
                                              RiskAssessment.subject_id == Transaction.id)).where(where).subquery())
    totals = (await db.execute(select(func.count(), func.coalesce(func.sum(source.c.amount), 0),
                                      func.count().filter(source.c.alerted), func.max(source.c.total_score),
                                      func.bool_and(source.c.is_simulated)))).one()
    rows = (await db.execute(select(source).order_by(source.c.occurred_at.desc()).limit(MAX_TRANSFERS))).all()
    return totals, rows


async def groups(db: AsyncSession, a: datetime, b: datetime) -> dict[str, Any]:
    links, hubs = await _links(db, a, b)
    found = sorted(_components(links), key=lambda g: (-len({x["account"] for x in g}), -sum(x["amount"] for x in g),
                                                      _node_id(min(x["key"] for x in g))))
    shown = found[:MAX_GROUPS]
    ids = {x["account"] for g in shown for x in g}
    people = {p.id: p for p in await db.execute(select(
        BankAccount.id, BankAccount.account_ref, BankAccount.holder_name, BankAccount.branch_city)
        .where(BankAccount.id.in_(ids)))}
    open_alerts: dict[uuid.UUID, list[Any]] = defaultdict(list)
    rows = await db.execute(
        select(Alert, IncidentAlert.incident_id).outerjoin(IncidentAlert, IncidentAlert.alert_id == Alert.id)
        .where(Alert.account_id.in_(ids), Alert.status != "resolved").order_by(Alert.last_seen_at.desc()))
    for r, incident_id in rows:
        open_alerts[r.account_id].append(
            {"id": r.id, "reference": r.reference, "severity": r.severity, "incident_id": incident_id})

    out = []
    for g in shown:
        (count, value, alerted, top, simulated), transfers = await _transfers(db, g, a, b)
        things: dict[Any, list[dict[str, Any]]] = defaultdict(list)
        for x in g:
            things[x["key"]].append(x)
        members = sorted({x["account"] for x in g}, key=lambda i: people[i].holder_name)
        out.append({
            "id": _node_id(min(things)), "first_seen": min(x["first"] for x in g), "last_seen": max(x["last"] for x in g),
            "transfers": count, "value": float(value), "transfers_alerted": alerted, "highest_score": top,
            "currency": transfers[0].currency if transfers else "INR", "is_simulated": bool(simulated),
            "customers": [{"id": i, "account_ref": people[i].account_ref, "holder_name": people[i].holder_name,
                           "branch_city": people[i].branch_city, "open_alerts": open_alerts[i]} for i in members],
            "shared": [{"id": _node_id(k), "kind": k[0], "label": k[1][0] if k[0] == "payee" else k[1],
                        "detail": f"{k[1][1]} {k[1][2]}" if k[0] == "payee" else None, "customers": len(xs),
                        "events": sum(x["events"] for x in xs), "failures": sum(x["failures"] for x in xs),
                        "amount": sum(x["amount"] for x in xs)}
                       for k, xs in sorted(things.items(), key=lambda kv: (-len(kv[1]), kv[0][0], str(kv[0][1])))],
            "links": [{"account_id": x["account"], "shared_id": _node_id(x["key"]), "events": x["events"],
                       "amount": x["amount"]} for x in g],
            "recent_transfers": [{"id": t.id, "account_id": t.account_id, "amount": str(t.amount),
                                  "currency": t.currency, "occurred_at": t.occurred_at, "risk_score": t.total_score,
                                  "risk_level": t.level, "alerted": t.alerted} for t in transfers]})
    return {"range": {"from": a, "to": b}, "total_groups": len(found), "ignored_hubs": hubs, "hub_limit": HUB_LIMIT,
            "groups": out}

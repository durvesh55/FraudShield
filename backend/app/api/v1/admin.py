from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from pydantic import AwareDatetime
from sqlalchemy import func, or_, select

from app.api.deps import CurrentUser, DbSession, Paging, Principal, require
from app.core.errors import AppError, Conflict, NotFound
from app.core.permissions import P, permissions_for
from app.db.base import utcnow
from app.models import Alert, AuditLog, BankAccount, Incident, Role, UserRole
from app.repositories import events as ev
from app.repositories.listing import like, page_out, paginate
from app.schemas.cases import AuditRow, ChainOut
from app.schemas.common import PageOut
from app.schemas.identity import (
    AccountsImportIn,
    AccountsImportOut,
    ApiKeyCreatedOut,
    ApiKeyIn,
    ApiKeyOut,
    InvitationCancelIn,
    InvitationIn,
    InvitationOut,
    MemberOut,
    MemberPatch,
    MembershipOut,
    OrganizationOut,
    OrganizationPatch,
    RoleOut,
)
from app.services import alerts as alert_svc
from app.services import api_keys, audit, invitations
from app.services import auth as auth_svc
from app.services import organizations as org_svc

users = APIRouter(prefix="/users", tags=["users"])
organizations = APIRouter(prefix="/organizations", tags=["organizations"])
audit_logs = APIRouter(prefix="/audit-logs", tags=["audit-logs"])
workspace = APIRouter(tags=["workspace"])

ReadUsers = Annotated[Principal, Depends(require(P.USERS_READ))]
ManageUsers = Annotated[Principal, Depends(require(P.USERS_MANAGE))]
ReadAudit = Annotated[Principal, Depends(require(P.AUDIT_READ))]


def _member(m: UserRole) -> MemberOut:
    return MemberOut(id=m.user.id, email=m.user.email, full_name=m.user.full_name, role=m.role.code,
                     role_name=m.role.name, is_active=m.is_active, mfa_enabled=m.user.mfa_enabled_at is not None,
                     last_login_at=m.user.last_login_at,
                     joined_at=m.created_at)


@users.get("", response_model=list[MemberOut])
async def list_users(db: DbSession, who: ReadUsers):
    rows = await db.scalars(select(UserRole).where(UserRole.organization_id == who.org_id))
    return sorted((_member(m) for m in rows), key=lambda m: (not m.is_active, m.full_name.lower()))


@users.get("/roles", response_model=list[RoleOut])
async def list_roles(db: DbSession, who: ReadUsers):
    rows = await db.scalars(select(Role))
    return sorted((RoleOut(code=r.code, name=r.name, description=r.description,
                           permissions=sorted(permissions_for(r.code))) for r in rows),
                  key=lambda r: -len(r.permissions))


async def _role(db: DbSession, code: str) -> Role:
    role = await db.scalar(select(Role).where(Role.code == code))
    if role is None:
        raise AppError("Unknown role", code="unknown_role", status_code=422)
    return role


@users.get("/invitations", response_model=list[InvitationOut])
async def list_invitations(who: ManageUsers):
    return await invitations.pending(who.org_id)


@users.post("/invitations", response_model=InvitationOut, status_code=202)
async def invite_user(body: InvitationIn, db: DbSession, who: ManageUsers, later: BackgroundTasks):
    entry = await invitations.invite(db, who, email=body.email, full_name=body.full_name, role=body.role)
    later.add_task(invitations.deliver, who.org_id, who.user_id, who.user.email, body.email)
    return entry


@users.post("/invitations/cancel", status_code=204)
async def cancel_invitation(body: InvitationCancelIn, db: DbSession, who: ManageUsers):
    await invitations.cancel(db, who, body.email)


@users.patch("/{user_id}", response_model=MemberOut)
async def update_user(user_id: uuid.UUID, body: MemberPatch, db: DbSession, who: ManageUsers):
    # Lock every admin row so two simultaneous demotions cannot leave the organization without one.
    members = (await db.scalars(select(UserRole).where(UserRole.organization_id == who.org_id)
                                .order_by(UserRole.id).with_for_update(of=UserRole))).all()
    m = next((x for x in members if x.user_id == user_id), None)
    if m is None:
        raise NotFound("User not found")
    if user_id == who.user_id:
        raise AppError("You cannot change your own role or access", code="self_change", status_code=409)
    before = {"role": m.role.code, "is_active": m.is_active}
    if body.role:
        m.role = await _role(db, body.role)
    if body.is_active is not None:
        m.is_active = body.is_active
    if not any(x.role.code == "org_admin" and x.is_active and x.user.is_active for x in members):
        raise Conflict("An organization needs at least one active admin", code="last_admin")
    after = {"role": m.role.code, "is_active": m.is_active}
    if after != before:
        await audit.by(db, who, "user.updated", "user", user_id, email=m.user.email, before=before, after=after)
    await db.commit()
    return _member(m)


# -- organization ------------------------------------------------------------------------------
@organizations.get("/current", response_model=OrganizationOut)
async def current_org(who: Annotated[Principal, Depends(require(P.ORG_READ))]):
    return auth_svc.organization_out(who.organization)


@organizations.patch("/current", response_model=OrganizationOut)
async def update_org(body: OrganizationPatch, db: DbSession,
                     who: Annotated[Principal, Depends(require(P.ORG_MANAGE))]):
    org, changes = who.organization, body.model_dump(exclude_none=True)
    if body.require_mfa and who.user.mfa_enabled_at is None:
        raise Conflict("Turn on two-factor sign-in for yourself first", code="mfa_off")
    before: dict[str, Any] = {}
    settings = dict(org.settings)
    for key, value in changes.items():
        if key in ("alert_threshold", "audit_reads", "require_mfa"):
            before[key], settings[key] = settings.get(key), value
        else:
            before[key] = getattr(org, key)
            setattr(org, key, value)
    org.settings = settings
    if changes:
        await audit.by(db, who, "organization.updated", "organization", org.id, before=before, after=changes)
    await db.commit()
    return auth_svc.organization_out(org)


@organizations.post("/accounts/import", response_model=AccountsImportOut)
async def import_accounts(body: AccountsImportIn, db: DbSession,
                          who: Annotated[Principal, Depends(require(P.ORG_MANAGE))]):
    rows = await asyncio.to_thread(org_svc.parse_accounts, body.csv)
    added, present = await org_svc.add_accounts(db, who.org_id, rows)
    await audit.by(db, who, "accounts.imported", "organization", who.org_id, added=added)
    await db.commit()
    return AccountsImportOut(added=added, already_present=present)


@organizations.post("/accounts/samples", response_model=AccountsImportOut, status_code=201)
async def add_sample_accounts(db: DbSession, who: Annotated[Principal, Depends(require(P.ORG_MANAGE))]):
    return AccountsImportOut(added=await org_svc.add_sample_accounts(db, who), already_present=0)


@organizations.get("/api-keys", response_model=list[ApiKeyOut])
async def list_api_keys(db: DbSession, who: Annotated[Principal, Depends(require(P.ORG_MANAGE))]):
    return await api_keys.listing(db)


@organizations.post("/api-keys", response_model=ApiKeyCreatedOut, status_code=201)
async def create_api_key(body: ApiKeyIn, db: DbSession, who: Annotated[Principal, Depends(require(P.ORG_MANAGE))]):
    row, key = await api_keys.create(db, who, body.name, body.expires_in_days)
    return ApiKeyCreatedOut(**ApiKeyOut.model_validate(row).model_dump(), key=key)


@organizations.delete("/api-keys/{key_id}", status_code=204)
async def revoke_api_key(key_id: uuid.UUID, db: DbSession,
                         who: Annotated[Principal, Depends(require(P.ORG_MANAGE))]):
    await api_keys.revoke(db, who, key_id)


@organizations.get("/memberships", response_model=list[MembershipOut])
async def memberships(db: DbSession, who: CurrentUser):
    return (await auth_svc.me(db, who)).memberships


# -- audit log ---------------------------------------------------------------------------------
@audit_logs.get("", response_model=PageOut[AuditRow])
async def list_audit(
    db: DbSession, who: ReadAudit, page: Paging, q: Annotated[str | None, Query(max_length=100)] = None,
    category: Annotated[str | None, Query(pattern=r"^[a-z_]{2,30}$")] = None, actor_id: uuid.UUID | None = None,
    target_id: Annotated[str | None, Query(max_length=64)] = None, date_from: AwareDatetime | None = None,
    date_to: AwareDatetime | None = None,
):
    stmt = select(AuditLog)
    if q:
        t = like(q)
        stmt = stmt.where(or_(AuditLog.action.ilike(t, escape="\\"), AuditLog.actor_email.ilike(t, escape="\\"),
                              AuditLog.details["reference"].astext.ilike(t, escape="\\"),
                              AuditLog.ip_address.ilike(t, escape="\\")))
    if category:
        stmt = stmt.where(func.split_part(AuditLog.action, ".", 1) == category)
    if actor_id:
        stmt = stmt.where(AuditLog.actor_id == actor_id)
    if target_id:
        stmt = stmt.where(AuditLog.target_id == target_id)
    if date_from:
        stmt = stmt.where(AuditLog.created_at >= date_from)
    if date_to:
        stmt = stmt.where(AuditLog.created_at < date_to)
    rows, total = await paginate(db, stmt, page, [AuditLog.seq.desc()])
    return page_out([r[0] for r in rows], total, page)


@audit_logs.get("/verify-chain", response_model=ChainOut)
async def verify_chain(db: DbSession, who: ReadAudit):
    return await audit.verify_chain(db, who.org_id)


# -- search and notifications ------------------------------------------------------------------
@workspace.get("/search")
async def search(db: DbSession, who: CurrentUser, q: Annotated[str, Query(min_length=2, max_length=100)]
                 ) -> list[dict[str, Any]]:
    """Command palette search. Each section respects the caller's permissions."""
    out: list[dict[str, Any]] = []
    if who.can(P.ALERTS_READ):
        rows = await db.execute(alert_svc.query(alert_svc.AlertFilter(q=q)).order_by(Alert.last_seen_at.desc()).limit(5))
        out += [{"type": "alert", "id": str(a.id), "title": f"{a.reference} · {a.title}",
                 "subtitle": f"{acc.holder_name} · {a.severity.capitalize()} · {a.status.replace('_', ' ')}"}
                for a, acc in rows]
    if who.can(P.INCIDENTS_READ):
        from app.services import incidents as inc

        rows = await db.execute(inc.query(inc.IncidentFilter(q=q)).order_by(Incident.updated_at.desc()).limit(5))
        out += [{"type": "incident", "id": str(i.id), "title": f"{i.reference} · {i.title}",
                 "subtitle": f"{i.priority.capitalize()} priority · {i.status}"} for i, _, _ in rows]
    if who.can(P.TRANSACTIONS_READ):
        rows = await db.execute(ev.transactions(ev.EventFilter(q=q)).order_by(
            ev.Transaction.occurred_at.desc()).limit(5))
        out += [{"type": "transaction", "id": str(t.id),
                 "title": f"{t.account.holder_name} · {t.currency} {t.amount:,.2f}",
                 "subtitle": f"{t.external_event_id} · risk {score if score is not None else '–'}"}
                for t, score, _ in rows]
        accounts = await db.scalars(select(BankAccount).where(or_(
            BankAccount.holder_name.ilike(like(q), escape="\\"), BankAccount.account_ref.ilike(like(q), escape="\\")))
            .order_by(BankAccount.holder_name).limit(5))
        out += [{"type": "account", "id": str(a.id), "title": a.holder_name,
                 "subtitle": f"{a.account_ref} · {a.account_number_masked}"} for a in accounts]
    return out


@workspace.get("/notifications")
async def notifications(db: DbSession, who: CurrentUser) -> dict[str, Any]:
    """High-severity open alerts plus work assigned to the caller, from the last 14 days."""
    since, seen = utcnow() - timedelta(days=14), who.membership.notifications_seen_at
    items: list[dict[str, Any]] = []
    rows = await db.execute(alert_svc.query(alert_svc.AlertFilter()).where(
        Alert.updated_at >= since, Alert.status != "resolved",
        or_(Alert.severity.in_(("HIGH", "CRITICAL")), Alert.assignee_id == who.user_id))
        .order_by(Alert.updated_at.desc()).limit(20))
    for a, acc in rows:
        mine = a.assignee_id == who.user_id
        items.append({"id": f"alert-{a.id}", "type": "alert", "link": f"/alerts/{a.id}", "severity": a.severity,
                      "title": a.title, "at": a.updated_at,
                      "body": f"{a.reference} · {acc.holder_name}{' · assigned to you' if mine else ''}"})
    cases = await db.scalars(select(Incident).where(
        Incident.updated_at >= since, Incident.assignee_id == who.user_id,
        Incident.status.not_in(("resolved", "closed"))).order_by(Incident.updated_at.desc()).limit(20))
    items += [{"id": f"incident-{i.id}", "type": "incident", "link": f"/incidents/{i.id}",
               "severity": i.priority.upper(), "title": i.title, "at": i.updated_at,
               "body": f"{i.reference} · assigned to you"} for i in cases]
    items.sort(key=lambda n: n["at"], reverse=True)
    for n in items:
        n["unread"] = seen is None or n["at"] > seen
    return {"items": items[:20], "unread": sum(n["unread"] for n in items)}


@workspace.post("/notifications/seen", status_code=204)
async def notifications_seen(db: DbSession, who: CurrentUser):
    who.membership.notifications_seen_at = utcnow()
    await db.commit()

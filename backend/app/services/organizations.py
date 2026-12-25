"""Creating organizations and registering the customer accounts they monitor."""

from __future__ import annotations

import csv
import io
import itertools
import random
import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import ClientInfo, Principal
from app.core.errors import AppError, Conflict
from app.db.base import utcnow
from app.models import BankAccount, Beneficiary, Organization, Role, User, UserRole
from app.services import audit
from app.services.detection_config import ensure_rules
from app.simulator.scenarios import PAYEES, Persona

MAX_IMPORT, MAX_COLUMNS = 10_000, 50
_SAMPLE_HOLDERS = ["Sample Customer One", "Sample Customer Two", "Sample Customer Three", "Sample Customer Four"]


def make_slug(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "organization"
    return f"{base}-{secrets.token_hex(3)}"


async def create(db: AsyncSession, *, name: str, slug: str, timezone: str, email: str, full_name: str,
                 password_hash: str, by_operator: bool, client: ClientInfo | None = None) -> tuple[uuid.UUID, uuid.UUID]:
    """Adds an organization, its first admin and its detection rules. The caller commits."""
    from app.services.auth import bind_context  # auth uses this module too

    org_id = uuid.uuid4()
    await bind_context(db, org_id=org_id, user_id=None)
    db.add(Organization(id=org_id, name=name, slug=slug, timezone=timezone,
                        settings={"alert_threshold": 60, "audit_reads": False}))
    user = User(id=uuid.uuid4(), email=email, full_name=full_name, password_hash=password_hash)
    db.add(user)
    await db.flush()
    role = await db.scalar(select(Role).where(Role.code == "org_admin"))
    db.add(UserRole(user_id=user.id, organization_id=org_id, role_id=role.id))
    await ensure_rules(db, org_id)
    await audit.record(db, org_id=org_id, action="organization.created", actor_id=None if by_operator else user.id,
                       actor_email="operator" if by_operator else email, target_type="organization",
                       target_id=org_id, client=client)
    return org_id, user.id


def parse_accounts(text: str) -> list[dict[str, Any]]:
    """Checks every row before anything is stored; the first bad row stops the import."""
    def bad(message: str) -> AppError:
        return AppError(message, code="invalid_csv", status_code=422)

    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    try:
        reader = csv.DictReader(io.StringIO(text.removeprefix("\ufeff")))
        # Every row becomes a dict with one entry per header column, so both limits must hold while reading.
        if len(reader.fieldnames or []) > MAX_COLUMNS:
            raise bad(f"The file has more than {MAX_COLUMNS} columns")
        rows = list(itertools.islice(reader, MAX_IMPORT + 1))
    except csv.Error as exc:
        raise bad("The file is not a readable CSV") from exc
    if len(rows) > MAX_IMPORT:
        raise bad(f"Import at most {MAX_IMPORT} accounts at a time")
    for n, row in enumerate(rows, 2):
        r = {k.strip(): v.strip() for k, v in row.items() if isinstance(k, str) and isinstance(v, str)}
        ref, holder, last4 = r.get("account_ref", ""), r.get("holder_name", ""), r.get("last4", "")
        if (not 0 < len(ref) <= 40 or not 0 < len(holder) <= 200 or not re.fullmatch(r"[0-9]{4}", last4)
                or "\x00" in "".join(r.values())):
            raise bad(f"Line {n}: account_ref, holder_name and a 4-digit last4 are required")
        if len(r.get("account_type", "")) > 20 or len(r.get("branch_city", "")) > 80:
            raise bad(f"Line {n}: account_type or branch_city is too long")
        if ref in seen:
            raise bad(f"Line {n}: account_ref {ref} appears twice")
        seen.add(ref)
        try:
            opened = datetime.fromisoformat(r["opened_at"]).replace(tzinfo=UTC) if r.get("opened_at") else utcnow()
        except ValueError:
            raise bad(f"Line {n}: opened_at must look like 2024-01-31") from None
        out.append({"account_ref": ref, "holder_name": holder, "account_number_masked": f"XXXXXXXX{last4}",
                    "account_type": r.get("account_type") or "savings", "branch_city": r.get("branch_city", ""),
                    "opened_at": opened})
    if not out:
        raise bad("The file has no accounts. The first line must name the columns")
    return out


async def add_accounts(db: AsyncSession, org_id: uuid.UUID, rows: list[dict[str, Any]]) -> tuple[int, int]:
    """Accounts that already exist are left alone. The caller records the audit entry and commits."""
    known = set(await db.scalars(select(BankAccount.account_ref)))
    new = [r for r in rows if r["account_ref"] not in known]
    db.add_all(BankAccount(id=uuid.uuid4(), organization_id=org_id, is_simulated=False, **r) for r in new)
    await db.flush()
    return len(new), len(rows) - len(new)


async def add_sample_accounts(db: AsyncSession, who: Principal) -> int:
    """Invented customers for the simulator, which refuses to touch real accounts."""
    if await db.scalar(select(BankAccount.id).where(BankAccount.is_simulated.is_(True)).limit(1)):
        raise Conflict("Sample accounts have already been added", code="samples_exist")
    now = utcnow()
    for n, holder in enumerate(_SAMPLE_HOLDERS, 1):
        ref = f"SAMPLE-{n:03d}"
        rng = random.Random(f"sample:{who.org_id}:{ref}")
        account = BankAccount(id=uuid.uuid4(), organization_id=who.org_id, account_ref=ref, holder_name=holder,
                              account_number_masked=f"XXXXXXXX{rng.randint(0, 9999):04d}", is_simulated=True,
                              branch_city=Persona.of(ref).city, opened_at=now - timedelta(days=700))
        db.add(account)
        await db.flush()
        for name, bank, ifsc in rng.sample(PAYEES, 3):
            db.add(Beneficiary(organization_id=who.org_id, account_id=account.id, name=name, bank_name=bank,
                               ifsc=ifsc, account_number_masked=f"XXXXXXXX{rng.randint(0, 9999):04d}",
                               added_at=now - timedelta(days=rng.randint(60, 380))))
    await audit.by(db, who, "accounts.samples_added", "organization", who.org_id, added=len(_SAMPLE_HOLDERS))
    await db.commit()
    return len(_SAMPLE_HOLDERS)

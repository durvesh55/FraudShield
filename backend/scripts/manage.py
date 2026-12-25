"""Operator commands that have no web page, because no signed-in user may run them.

    python scripts/manage.py create-org --name "Example Bank" --slug example --email head@example.com --full-name "A Name"
    python scripts/manage.py import-accounts --slug example --email head@example.com accounts.csv

create-org asks for the first admin's password (or reads FS_ADMIN_PASSWORD).
import-accounts reads a CSV with the columns account_ref, holder_name, last4 and optionally account_type,
branch_city and opened_at (YYYY-MM-DD). Accounts that already exist are left alone; any bad row stops the import.
Both connect as the schema owner (FS_DATABASE_ADMIN_URL). Row-level security binds the owner too, so the
organization is looked up through a member's email.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import getpass
import os
import re
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import ValidationError  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.base import utcnow  # noqa: E402
from app.db.session import TenantSyncSession  # noqa: E402
from app.models import BankAccount, Organization, Role, User, UserRole  # noqa: E402
from app.schemas.identity import MemberCreate, OrganizationPatch  # noqa: E402
from app.services import audit  # noqa: E402
from app.services.auth import bind_context  # noqa: E402
from app.services.detection_config import ensure_rules  # noqa: E402


async def create_org(db: AsyncSession, *, name: str, slug: str, timezone: str, email: str, full_name: str,
                     password: str) -> uuid.UUID:
    admin = MemberCreate(email=email, full_name=full_name, role="org_admin", password=password)
    OrganizationPatch(name=name, timezone=timezone)
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,40}", slug):
        raise SystemExit("--slug may contain lowercase letters, digits and hyphens")
    if await db.scalar(select(User.id).where(User.email == admin.email)):
        raise SystemExit("That email address already has an account")
    org_id = uuid.uuid4()
    await bind_context(db, org_id=org_id, user_id=None)
    db.add(Organization(id=org_id, name=name, slug=slug, timezone=timezone,
                        settings={"alert_threshold": 60, "audit_reads": False}))
    user = User(id=uuid.uuid4(), email=admin.email, full_name=admin.full_name,
                password_hash=hash_password(admin.password))
    db.add(user)
    await db.flush()
    role = await db.scalar(select(Role).where(Role.code == "org_admin"))
    db.add(UserRole(user_id=user.id, organization_id=org_id, role_id=role.id))
    await ensure_rules(db, org_id)
    await audit.record(db, org_id=org_id, action="organization.created", actor_email="operator",
                       target_type="organization", target_id=org_id)
    await db.commit()
    return org_id


def read_accounts(path: Path) -> list[dict]:
    out, seen = [], set()
    with path.open(newline="", encoding="utf-8-sig") as f:
        for n, row in enumerate(csv.DictReader(f), 2):
            r = {k: (v or "").strip() for k, v in row.items() if k}
            ref, holder, last4 = r.get("account_ref", ""), r.get("holder_name", ""), r.get("last4", "")
            if not 0 < len(ref) <= 40 or not 0 < len(holder) <= 200 or not re.fullmatch(r"[0-9]{4}", last4):
                raise SystemExit(f"Line {n}: account_ref, holder_name and a 4-digit last4 are required")
            if ref in seen:
                raise SystemExit(f"Line {n}: account_ref {ref} appears twice")
            seen.add(ref)
            try:
                opened = datetime.fromisoformat(r["opened_at"]).replace(tzinfo=UTC) if r.get("opened_at") else utcnow()
            except ValueError:
                raise SystemExit(f"Line {n}: opened_at must look like 2024-01-31") from None
            out.append({"account_ref": ref, "holder_name": holder, "account_number_masked": f"XXXXXXXX{last4}",
                        "account_type": r.get("account_type") or "savings", "branch_city": r.get("branch_city", ""),
                        "opened_at": opened})
    return out


async def import_accounts(db: AsyncSession, *, slug: str, email: str, rows: list[dict]) -> tuple[int, int]:
    user_id = await db.scalar(select(User.id).where(User.email == email))
    await bind_context(db, org_id=None, user_id=user_id)
    org_id = await db.scalar(select(Organization.id).where(Organization.slug == slug))
    if user_id is None or org_id is None:
        raise SystemExit("No organization with that slug and member email")
    await bind_context(db, org_id=org_id, user_id=None)
    known = set(await db.scalars(select(BankAccount.account_ref)))
    new = [r for r in rows if r["account_ref"] not in known]
    db.add_all(BankAccount(id=uuid.uuid4(), organization_id=org_id, is_simulated=False, **r) for r in new)
    await audit.record(db, org_id=org_id, action="accounts.imported", actor_email="operator",
                       target_type="organization", target_id=org_id, details={"added": len(new)})
    await db.commit()
    return len(new), len(rows) - len(new)


async def run(args: argparse.Namespace) -> None:
    url = get_settings().database_admin_url
    if not url:
        raise SystemExit("Set FS_DATABASE_ADMIN_URL first")
    engine = create_async_engine(url)
    try:
        async with async_sessionmaker(engine, expire_on_commit=False, sync_session_class=TenantSyncSession)() as db:
            if args.command == "create-org":
                password = os.environ.get("FS_ADMIN_PASSWORD") or getpass.getpass("Password for the first admin: ")
                await create_org(db, name=args.name, slug=args.slug, timezone=args.timezone, email=args.email,
                                 full_name=args.full_name, password=password)
                print(f"Created {args.name}. {args.email} can sign in now.")
            else:
                added, skipped = await import_accounts(db, slug=args.slug, email=args.email,
                                                       rows=read_accounts(args.file))
                print(f"Added {added} accounts; {skipped} already existed.")
    except ValidationError as exc:
        # The input itself is left out: it may be a password.
        raise SystemExit("; ".join(f"{e['loc'][-1]}: {e['msg']}" for e in exc.errors())) from None
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="FraudShield operator commands")
    sub = parser.add_subparsers(dest="command", required=True)
    org = sub.add_parser("create-org", help="create an organization and its first admin")
    org.add_argument("--name", required=True)
    org.add_argument("--full-name", required=True)
    org.add_argument("--timezone", default="Asia/Kolkata")
    accounts = sub.add_parser("import-accounts", help="register customer accounts from a CSV file")
    accounts.add_argument("file", type=Path)
    for p in (org, accounts):
        p.add_argument("--slug", required=True, help="short name of the organization")
        p.add_argument("--email", required=True, help="email of the organization's admin")
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()

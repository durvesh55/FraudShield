"""Operator commands that have no web page, because no signed-in user may run them.

    python scripts/manage.py create-org --name "Example Bank" --slug example --email head@example.com --full-name "A Name"
    python scripts/manage.py import-accounts --slug example --email head@example.com accounts.csv
    python scripts/manage.py reset-mfa --email someone@example.com

create-org asks for the first admin's password (or reads FS_ADMIN_PASSWORD).
import-accounts reads a CSV with the columns account_ref, holder_name, last4 and optionally account_type,
branch_city and opened_at (YYYY-MM-DD). Accounts that already exist are left alone; any bad row stops the import.
All connect as the schema owner (FS_DATABASE_ADMIN_URL). Row-level security binds the owner too, so the
organization is looked up through a member's email.
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import re
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import ValidationError  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.errors import AppError  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.session import TenantSyncSession  # noqa: E402
from app.models import Organization, User  # noqa: E402
from app.schemas.identity import MemberCreate, OrganizationPatch  # noqa: E402
from app.services import audit, organizations  # noqa: E402
from app.services.auth import active_memberships, bind_context, clear_mfa, end_all_sessions  # noqa: E402


async def create_org(db: AsyncSession, *, name: str, slug: str, timezone: str, email: str, full_name: str,
                     password: str) -> uuid.UUID:
    admin = MemberCreate(email=email, full_name=full_name, role="org_admin", password=password)
    OrganizationPatch(name=name, timezone=timezone)
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,40}", slug):
        raise SystemExit("--slug may contain lowercase letters, digits and hyphens")
    if await db.scalar(select(User.id).where(User.email == admin.email)):
        raise SystemExit("That email address already has an account")
    org_id, _ = await organizations.create(db, name=name, slug=slug, timezone=timezone, email=admin.email,
                                           full_name=admin.full_name, password_hash=hash_password(admin.password),
                                           by_operator=True)
    await db.commit()
    return org_id


async def reset_mfa(db: AsyncSession, *, email: str) -> None:
    """For someone who lost both their phone and their recovery codes. Confirm who they are first."""
    user = await db.scalar(select(User).where(User.email == email))
    if user is None:
        raise SystemExit("No account with that email address")
    await bind_context(db, org_id=None, user_id=user.id)
    memberships = await active_memberships(db, user.id)
    clear_mfa(user)
    await end_all_sessions(db, user.id)
    for m in memberships:
        await bind_context(db, org_id=m.organization_id, user_id=user.id)
        await audit.record(db, org_id=m.organization_id, action="auth.mfa_reset", actor_email="operator",
                           target_type="user", target_id=user.id)
    await db.commit()


def read_accounts(path: Path) -> list[dict]:
    try:
        return organizations.parse_accounts(path.read_text(encoding="utf-8-sig"))
    except AppError as exc:
        raise SystemExit(exc.message) from None


async def import_accounts(db: AsyncSession, *, slug: str, email: str, rows: list[dict]) -> tuple[int, int]:
    user_id = await db.scalar(select(User.id).where(User.email == email))
    await bind_context(db, org_id=None, user_id=user_id)
    org_id = await db.scalar(select(Organization.id).where(Organization.slug == slug))
    if user_id is None or org_id is None:
        raise SystemExit("No organization with that slug and member email")
    await bind_context(db, org_id=org_id, user_id=None)
    added, skipped = await organizations.add_accounts(db, org_id, rows)
    await audit.record(db, org_id=org_id, action="accounts.imported", actor_email="operator",
                       target_type="organization", target_id=org_id, details={"added": added})
    await db.commit()
    return added, skipped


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
            elif args.command == "reset-mfa":
                await reset_mfa(db, email=args.email)
                print(f"Two-factor sign-in is off for {args.email}, and their sessions have ended.")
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
    mfa = sub.add_parser("reset-mfa", help="turn off two-factor sign-in for someone who lost their phone and codes")
    for p in (org, accounts):
        p.add_argument("--slug", required=True, help="short name of the organization")
    for p in (org, accounts, mfa):
        p.add_argument("--email", required=True, help="the person's email address")
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()

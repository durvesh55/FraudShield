"""Creates two demo organizations with users, synthetic accounts and 30 days of simulated history.

    python scripts/seed_demo.py            # skips organizations that already exist
    python scripts/seed_demo.py --quick    # small data set for tests

Connects as the schema owner because the runtime role cannot create organizations. Row-Level
Security is FORCEd, so even the owner needs the tenant context set for every write.
"""

from __future__ import annotations

import argparse
import asyncio
import random
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402

from app.api.deps import ClientInfo, Principal  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.permissions import permissions_for  # noqa: E402
from app.core.security import hash_password, validate_password_strength  # noqa: E402
from app.db.base import utcnow  # noqa: E402
from app.db.session import TenantSyncSession  # noqa: E402
from app.ml import training  # noqa: E402
from app.models import Alert, BankAccount, Beneficiary, Organization, Role, User, UserRole  # noqa: E402
from app.services import alerts, audit, incidents  # noqa: E402
from app.services.auth import bind_context  # noqa: E402
from app.services.detection_config import ensure_rules  # noqa: E402
from app.services.ingestion import Ingestor, Provenance  # noqa: E402
from app.simulator.runner import Player  # noqa: E402
from app.simulator.scenarios import (  # noqa: E402
    BY_CODE,
    PAYEES,
    SCENARIOS,
    Build,
    Persona,
    SimEvent,
    generate,
)

ORGS = [
    {"name": "Meridian Cooperative Bank", "slug": "meridian", "prefix": "MCB", "holders": [
        "Aarav Kulkarni", "Diya Menon", "Rohan Deshpande", "Ishita Rao", "Kabir Sethi", "Ananya Iyer",
        "Vikram Joshi", "Neha Bhatt", "Arjun Pillai", "Tara Fernandes", "Sanjay Gokhale", "Leela Nair"]},
    {"name": "Northwind Payments", "slug": "northwind", "prefix": "NWP", "holders": [
        "Imran Qureshi", "Pooja Reddy", "Dev Malhotra", "Sana Kapoor", "Nikhil Shetty", "Ritu Saxena"]},
]
# (email local part, name, role). admin@ belongs to both organizations to demonstrate switching.
PEOPLE = [("admin", "Priya Sharma", "org_admin"), ("manager", "Karan Mehta", "security_manager"),
          ("analyst", "Riya Kapoor", "soc_analyst"), ("auditor", "Suresh Nambiar", "auditor"),
          ("viewer", "Meera Das", "viewer")]


def background_day(ref: str, day: int) -> list[SimEvent]:
    """An ordinary day for one customer; offsets are seconds after local midnight."""
    rng, persona = random.Random(f"history:{ref}:{day}"), Persona.of(ref)
    b = Build(rng, persona, 0, f"history:{ref}")
    for _ in range(rng.choice([0, 1, 1, 2, 2, 3])):
        at = rng.uniform(persona.start_hour, persona.end_hour) * 3600
        if rng.random() < 0.06:
            b.auth(at - 30, "login", "failure")  # people mistype passwords
        b.auth(at, "login", "success")
        if rng.random() < 0.5:
            b.auth(at + 15, "otp_verification", "success")
        # Occasional legitimate large payments keep false positives realistic.
        scale = rng.uniform(8, 30) if rng.random() < 0.02 else 1.0
        b.pay(at + 90, b.usual_amount() * scale, note="Everyday payment")
    return b.events


async def seed_org(db: AsyncSession, spec: dict, password: str, admin_email: str, *, quick: bool) -> None:
    org_id = uuid.uuid4()
    await bind_context(db, org_id=org_id, user_id=None)
    org = Organization(id=org_id, name=spec["name"], slug=spec["slug"], is_demo=True,
                       settings={"alert_threshold": 60, "audit_reads": False})
    db.add(org)
    await db.flush()
    roles = {r.code: r for r in await db.scalars(select(Role))}
    for local, name, role in PEOPLE:
        email = f"{local}@{spec['slug']}.example"
        user = User(id=uuid.uuid4(), email=email, full_name=name, password_hash=hash_password(password))
        db.add(user)
        await db.flush()
        db.add(UserRole(user_id=user.id, organization_id=org_id, role_id=roles[role].id))
    shared = await db.scalar(select(User).where(User.email == admin_email))
    if spec["slug"] != "meridian" and shared:
        db.add(UserRole(user_id=shared.id, organization_id=org_id, role_id=roles["org_admin"].id))
    await ensure_rules(db, org_id)
    await audit.record(db, org_id=org_id, action="organization.created", actor_email="seed-script",
                       target_type="organization", target_id=org_id)

    now, zone, days = utcnow(), ZoneInfo(org.timezone), 12 if quick else 30
    accounts: list[BankAccount] = []
    for n, holder in enumerate(spec["holders"], 1):
        ref = f"{spec['prefix']}-{100000 + n * 137}"
        rng = random.Random(f"account:{ref}")
        account = BankAccount(
            id=uuid.uuid4(), organization_id=org_id, account_ref=ref, holder_name=holder,
            account_number_masked=f"XXXXXXXX{rng.randint(0, 9999):04d}", is_simulated=True,
            account_type=rng.choice(["savings", "savings", "current"]), branch_city=Persona.of(ref).city,
            opened_at=now - timedelta(days=rng.randint(400, 3000)))
        db.add(account)
        await db.flush()
        for name, bank, ifsc in rng.sample(PAYEES, 3):
            db.add(Beneficiary(organization_id=org_id, account_id=account.id, name=name, bank_name=bank, ifsc=ifsc,
                               account_number_masked=f"XXXXXXXX{rng.randint(0, 9999):04d}",
                               added_at=now - timedelta(days=rng.randint(60, 380))))
        accounts.append(account)
    await db.commit()

    # Build one chronological stream: ordinary days plus an attack roughly every second day.
    midnight = now.astimezone(zone).replace(hour=0, minute=0, second=0, microsecond=0)
    stream: list[tuple[datetime, Player, SimEvent]] = []
    ingestor = await Ingestor.create(db, org)
    for account in accounts:
        player = Player(db, ingestor, account, f"hist-{account.account_ref}", Provenance(True, None, None))
        for back in range(days, -1, -1):
            start = midnight - timedelta(days=back)
            stream += [(start + timedelta(seconds=e.offset), player, e)
                       for e in background_day(account.account_ref, back)]
    attacks = [s for s in SCENARIOS if s.is_attack and s.accounts == 1]
    rng = random.Random(f"attacks:{spec['slug']}")
    for n, back in enumerate(range(days - 5, 0, -1 if not quick else -2)):
        s, account = attacks[n % len(attacks)], rng.choice(accounts)
        salt = f"{spec['slug']}-{n}"
        player = Player(db, ingestor, account, f"hist-atk{n:02d}-{account.account_ref}",
                        Provenance(True, None, s.code))
        start = midnight - timedelta(days=back) + timedelta(hours=BY_CODE[s.code].start_hour, minutes=10)
        amount = s.default_amount * rng.uniform(0.6, 1.2) if s.uses_amount else None
        stream += [(start + timedelta(seconds=e.offset), player, e)
                   for e in generate(s.code, account.account_ref, 1000 + n, amount, salt)]
    ring = BY_CODE["mule_ring"]
    victims = random.Random(f"ring:{spec['slug']}").sample(accounts, ring.accounts)
    player = Player(db, ingestor, victims[0], f"hist-ring-{victims[0].account_ref}",
                    Provenance(True, None, ring.code), victims[1:])
    start = midnight - timedelta(days=3) + timedelta(hours=ring.start_hour, minutes=10)
    stream += [(start + timedelta(seconds=e.offset), player, e)
               for e in generate(ring.code, victims[0].account_ref, 7, None, f"{spec['slug']}-ring")]
    stream = sorted((x for x in stream if x[0] < now), key=lambda x: x[0])
    for i, (at, player, e) in enumerate(stream, 1):
        await player.play(e, at)
        if i % 100 == 0:
            await db.commit()
            print(f"\r  {spec['name']}: {i}/{len(stream)} events", end="", flush=True)
    for account in accounts:
        await ingestor.refresh_baseline(account, now)
    await db.commit()
    print(f"\r  {spec['name']}: {len(stream)} events ingested and scored")
    if not quick:
        await work_old_cases(db, org, now)
        try:
            mv = await training.train(db, org_id, "isolation_forest", 0.05)
            await training.set_active(db, mv.id, True, None)
            print(f"  {spec['name']}: Isolation Forest v{mv.version} trained on {mv.training_rows} rows")
        except Exception as exc:  # noqa: BLE001  the demo is usable without a model
            await db.rollback()
            print(f"  {spec['name']}: no model trained ({exc})")


async def work_old_cases(db: AsyncSession, org: Organization, now: datetime) -> None:
    """Triage alerts older than ten days through the real services, so the demo opens with history."""
    m = await db.scalar(select(UserRole).join(User, User.id == UserRole.user_id).where(
        UserRole.organization_id == org.id, User.email == f"analyst@{org.slug}.example"))
    who = Principal(user=m.user, organization=org, role="soc_analyst", membership=m, jti="seed", token_exp=0,
                    client=ClientInfo(user_agent="seed-script"), permissions=permissions_for("soc_analyst"))
    old = list(await db.scalars(select(Alert).where(Alert.last_seen_at < now - timedelta(days=10))
                                .order_by(Alert.last_seen_at)))
    for n, alert in enumerate(old):
        if alert.severity == "CRITICAL":
            inc = await incidents.from_alert(db, who, alert.id, None, "Opened from the alert queue.", None)
            await incidents.add_note(db, who, inc.id, "Customer reached on the registered number and confirmed "
                                     "they did not make this transfer. (Simulated case)")
            await incidents.resolve(db, who, inc.id, "confirmed_fraud", "Simulated account takeover. Customer "
                                    "confirmed the activity was not theirs; referred to the bank's recovery team.")
        else:
            await alerts.resolve(db, who, alert.id, "benign" if n % 4 == 3 else "true_positive",
                                 "Reviewed against account history. (Simulated case)")


async def main(quick: bool, url: str | None = None, password: str | None = None) -> None:
    s = get_settings()
    password = password or s.seed_demo_password
    if not password:
        raise SystemExit("Set FS_SEED_DEMO_PASSWORD to the password demo users should have")
    validate_password_strength(password)
    engine = create_async_engine(url or s.database_admin_url or s.database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False, sync_session_class=TenantSyncSession)
    admin_email = "admin@meridian.example"
    for spec in ORGS:
        async with factory() as db:
            if await db.scalar(select(User.id).where(User.email == f"admin@{spec['slug']}.example")):
                print(f"  {spec['name']}: already seeded, skipped")
                continue
            await seed_org(db, spec, password, admin_email, quick=quick)
    await engine.dispose()
    print(f"Sign in as {admin_email} (or manager@, analyst@, auditor@, viewer@) with FS_SEED_DEMO_PASSWORD")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true")
    asyncio.run(main(parser.parse_args().quick))

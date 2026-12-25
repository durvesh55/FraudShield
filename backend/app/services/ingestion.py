"""Idempotent event ingestion: store the event, score it and raise alerts in ONE transaction."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, Conflict
from app.core.security import sha256_hex
from app.db.base import utcnow
from app.detection import scoring
from app.detection.context import Baseline, EventContext, RuleConfig
from app.detection.rules.catalog import SPECS
from app.ml import inference
from app.ml.features import build_features
from app.models import (
    Alert,
    AlertEvent,
    AuthEvent,
    BankAccount,
    Beneficiary,
    EventIngestionLog,
    ModelPrediction,
    Organization,
    RiskAssessment,
    RuleHit,
    Transaction,
)
from app.repositories import facts
from app.schemas.common import ApiInput
from app.schemas.events import AuthEventIn, BeneficiaryIn, IngestOut, TransactionIn
from app.services.detection_config import rule_configs, weights_of

BASELINE_MAX_AGE = timedelta(days=7)
# Suspicious events on one account belong to the same alert unless they are further apart than this.
ALERT_MERGE_GAP = timedelta(hours=24)
DEFAULT_ALERT_THRESHOLD = 60


@dataclass(slots=True)
class Provenance:
    """Where an event came from. Only the simulator may set anything here; API clients cannot."""

    is_simulated: bool = False
    run_id: uuid.UUID | None = None
    scenario: str | None = None
    label: str | None = None  # simulator ground truth: "fraud" | "normal"


REAL = Provenance()


class Ingestor:
    """Holds per-organization configuration so a batch or simulation loads it only once."""

    def __init__(self, db: AsyncSession, org: Organization, rules: list[RuleConfig]) -> None:
        self.db, self.org, self.rules = db, org, rules
        self.weights = weights_of(org)
        self.threshold = int(org.settings.get("alert_threshold", DEFAULT_ALERT_THRESHOLD))
        self.trust_hours = next((float((SPECS["FS-005"].defaults() | r.thresholds)["trust_after_hours"])
                                 for r in rules if r.code == "FS-005"), 24.0)

    @classmethod
    async def create(cls, db: AsyncSession, org: Organization) -> Ingestor:
        return cls(db, org, await rule_configs(db))

    # -- idempotency -------------------------------------------------------------------------
    async def _claim(self, kind: str, event: ApiInput, event_id: str,
                     prov: Provenance) -> tuple[EventIngestionLog, bool]:
        """Reserve the event id. Returns (ledger row, is_duplicate)."""
        digest = sha256_hex(kind + event.model_dump_json())
        await self.db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('event:' || :k, 0))"),
                              {"k": f"{self.org.id}:{event_id}"})
        seen = await self.db.scalar(select(EventIngestionLog).where(
            EventIngestionLog.external_event_id == event_id))
        if seen:
            if seen.payload_sha256 != digest:
                raise Conflict("external_event_id was already used with a different payload",
                               code="event_id_conflict")
            return seen, True
        row = EventIngestionLog(organization_id=self.org.id, external_event_id=event_id, event_kind=kind,
                                payload_sha256=digest, is_simulated=prov.is_simulated)
        self.db.add(row)
        return row, False

    async def _replay(self, log: EventIngestionLog) -> IngestOut:
        ra = await self.db.scalar(select(RiskAssessment).where(RiskAssessment.subject_id == log.result_id))
        alert_id = await self.db.scalar(select(AlertEvent.alert_id).where(AlertEvent.subject_id == log.result_id))
        return IngestOut(id=log.result_id, external_event_id=log.external_event_id, duplicate=True,
                         risk_score=ra.total_score if ra else None, risk_level=ra.level if ra else None,
                         alert_id=alert_id)

    async def _account(self, ref: str) -> BankAccount:
        """Lock the account row so concurrent events see each other's counts and share one alert."""
        account = await self.db.scalar(select(BankAccount).where(BankAccount.account_ref == ref)
                                       .with_for_update())
        if account is None:
            raise AppError("Unknown account_ref", code="unknown_account", status_code=422)
        return account

    async def _baseline(self, account: BankAccount, now: datetime) -> Baseline:
        stamp = account.baseline.get("computed_at")
        if stamp is None or now - datetime.fromisoformat(stamp) > BASELINE_MAX_AGE:
            await self.refresh_baseline(account, now)
        return Baseline.from_json(account.baseline)

    async def refresh_baseline(self, account: BankAccount, now: datetime) -> None:
        fresh = await facts.compute_baseline(self.db, account.id, now, self.org.timezone)
        if fresh:
            account.baseline = {k: getattr(fresh, k) for k in Baseline.__slots__} | {
                "computed_at": now.isoformat()}

    def _local_hour(self, at: datetime) -> int:
        return at.astimezone(ZoneInfo(self.org.timezone)).hour

    # -- public API --------------------------------------------------------------------------
    async def beneficiary(self, e: BeneficiaryIn, prov: Provenance = REAL) -> IngestOut:
        log, dup = await self._claim("beneficiary", e, e.external_event_id, prov)
        if dup:
            return await self._replay(log)
        account = await self._account(e.account_ref)
        row = Beneficiary(id=uuid.uuid4(), organization_id=self.org.id, account_id=account.id, name=e.name,
                          bank_name=e.bank_name, ifsc=e.ifsc, added_at=e.occurred_at,
                          account_number_masked=f"XXXXXXXX{e.account_number_last4}",
                          external_event_id=e.external_event_id, is_simulated=prov.is_simulated,
                          simulation_run_id=prov.run_id)
        self.db.add(row)
        log.result_id = row.id
        await self.db.flush()
        return IngestOut(id=row.id, external_event_id=e.external_event_id, duplicate=False)

    async def transaction(self, e: TransactionIn, prov: Provenance = REAL) -> IngestOut:
        log, dup = await self._claim("transaction", e, e.external_event_id, prov)
        if dup:
            return await self._replay(log)
        account = await self._account(e.account_ref)
        beneficiary = None
        if e.beneficiary_id:
            beneficiary = await self.db.scalar(select(Beneficiary).where(
                Beneficiary.id == e.beneficiary_id, Beneficiary.account_id == account.id))
            if beneficiary is None:
                raise AppError("Beneficiary does not belong to this account", code="unknown_beneficiary",
                               status_code=422)
        now, ip = e.occurred_at, str(e.ip_address) if e.ip_address else None
        baseline = await self._baseline(account, now)
        row = Transaction(
            id=uuid.uuid4(), organization_id=self.org.id, external_event_id=e.external_event_id,
            account_id=account.id, beneficiary_id=e.beneficiary_id, amount=e.amount, currency=e.currency,
            channel=e.channel, txn_type=e.txn_type, status=e.status, ip_address=ip, device_id=e.device_id,
            location_city=e.location_city, description=e.description, occurred_at=now,
            is_simulated=prov.is_simulated, simulation_run_id=prov.run_id, scenario=prov.scenario,
            sim_label=prov.label)
        self.db.add(row)
        log.result_id = row.id
        await self.db.flush()

        new_device, new_ip = await self._observe(account, e.device_id, ip, now, False, prov)
        ctx = EventContext(
            kind="transaction", occurred_at=now, local_hour=self._local_hour(now), baseline=baseline,
            amount=float(e.amount), currency=e.currency,
            txn_count=await facts.txn_counts(self.db, account.id, now, self.rules),
            value_sum=await facts.value_sums(self.db, account.id, now, self.rules),
            beneficiary_age_hours=((now - beneficiary.added_at).total_seconds() / 3600 if beneficiary else None),
            beneficiaries_added=await facts.beneficiary_additions(self.db, account.id, now, self.rules),
            is_new_device=new_device, is_new_ip=new_ip, device_id=e.device_id, ip_address=ip,
            failed_auth=await facts.failed_auth_counts(self.db, account.id, now, self.rules),
            hours_since_password_reset=await facts.hours_since_reset(self.db, account.id, now))
        out = await self._assess(ctx, account, row.id, e.external_event_id, prov)
        # Learn a device only from a payment that went through and looked acceptable. Otherwise a refused
        # probe, or the theft itself, would make the attacker's device familiar a day later.
        if e.status == "completed" and out.risk_level in ("LOW", "MEDIUM"):
            await self._observe(account, e.device_id, ip, now, True, prov)
        return out

    async def auth_event(self, e: AuthEventIn, prov: Provenance = REAL) -> IngestOut:
        log, dup = await self._claim("auth_event", e, e.external_event_id, prov)
        if dup:
            return await self._replay(log)
        account = await self._account(e.account_ref)
        now, ip = e.occurred_at, str(e.ip_address) if e.ip_address else None
        row = AuthEvent(
            id=uuid.uuid4(), organization_id=self.org.id, external_event_id=e.external_event_id,
            account_id=account.id, event_type=e.event_type, outcome=e.outcome, ip_address=ip,
            device_id=e.device_id, user_agent=e.user_agent, location_city=e.location_city, occurred_at=now,
            is_simulated=prov.is_simulated, simulation_run_id=prov.run_id, scenario=prov.scenario,
            sim_label=prov.label)
        self.db.add(row)
        log.result_id = row.id
        await self.db.flush()

        failed = e.outcome == "failure" and e.event_type in ("login", "otp_verification")
        # Never learn a device from a failed attempt, or an attacker could make theirs look familiar.
        new_device, new_ip = await self._observe(account, e.device_id, ip, now, e.outcome == "success", prov)
        ctx = EventContext(
            kind="auth_event", occurred_at=now, local_hour=self._local_hour(now),
            baseline=await self._baseline(account, now), is_new_device=new_device, is_new_ip=new_ip,
            device_id=e.device_id, ip_address=ip, is_auth_failure=failed,
            failed_auth=await facts.failed_auth_counts(self.db, account.id, now, self.rules))
        return await self._assess(ctx, account, row.id, e.external_event_id, prov)

    # -- scoring and alerting ----------------------------------------------------------------
    async def _observe(self, account: BankAccount, device: str | None, ip: str | None, now: datetime,
                       learn: bool, prov: Provenance) -> tuple[bool, bool]:
        return await facts.observe_access(
            self.db, org_id=self.org.id, account_id=account.id, device_id=device, ip=ip, now=now,
            trust_after_hours=self.trust_hours, learn=learn, run_id=prov.run_id)

    async def _assess(self, ctx: EventContext, account: BankAccount, subject_id: uuid.UUID, event_id: str,
                      prov: Provenance) -> IngestOut:
        result = scoring.evaluate(ctx, self.rules, self.weights)
        features = build_features(ctx) if ctx.kind == "transaction" else {}
        ra = RiskAssessment(
            id=uuid.uuid4(), organization_id=self.org.id, subject_type=ctx.kind, subject_id=subject_id,
            account_id=account.id, total_score=result.score, level=result.level,
            factor_contributions=result.contributions, weights_snapshot=self.weights, features=features,
            engine_version=scoring.ENGINE_VERSION, is_simulated=prov.is_simulated)
        ra.hits = [RuleHit(organization_id=self.org.id, rule_code=h.code, factor=h.factor, strength=h.strength,
                           contribution=h.contribution, explanation=h.explanation, details=h.details)
                   for h in result.hits]
        self.db.add(ra)
        await self.db.flush()

        if features:
            for p in await inference.predict(self.db, features):
                self.db.add(ModelPrediction(organization_id=self.org.id, model_version_id=p.version_id,
                                            assessment_id=ra.id, score=p.score, is_anomaly=p.is_anomaly))
                if p.algorithm == "isolation_forest":
                    ra.model_score = p.score  # shown next to the rule score, never added to it

        alert_id = None
        if result.score >= self.threshold or result.alert_always:
            alert_id = await self._raise_alert(ctx, account, ra, result, prov)
        await self.db.flush()
        return IngestOut(id=subject_id, external_event_id=event_id, duplicate=False, risk_score=result.score,
                         risk_level=result.level, alert_id=alert_id)

    async def _raise_alert(self, ctx: EventContext, account: BankAccount, ra: RiskAssessment,
                           result: scoring.Assessment, prov: Provenance) -> uuid.UUID:
        """Open an alert, or fold this event into the account's open alert if it is recent.

        The account row is locked, so two concurrent events cannot both open one. The partial unique
        index on `dedup_key` backs that up in the database.
        """
        codes = [h.code for h in sorted(result.hits, key=lambda h: -h.contribution)]
        # A rule configured to always alert is worth an analyst's look even when the score is low.
        severity = "MEDIUM" if result.level == "LOW" else result.level
        alert = await self.db.scalar(
            select(Alert).where(Alert.account_id == account.id, Alert.status != "resolved",
                                Alert.last_seen_at >= ctx.occurred_at - ALERT_MERGE_GAP,
                                Alert.first_seen_at <= ctx.occurred_at + ALERT_MERGE_GAP)
            .order_by(Alert.last_seen_at.desc()).limit(1).with_for_update(of=Alert))
        if alert is None:
            lead = next((h for h in sorted(result.hits, key=lambda h: -h.contribution)
                         if (SPECS[h.code].alert_always)), result.hits[0] if result.hits else None)
            title = SPECS[lead.code].name if lead else "Risk score above threshold"
            alert = Alert(id=uuid.uuid4(), organization_id=self.org.id, title=title, account_id=account.id,
                          dedup_key=f"{account.id}:{ctx.occurred_at.isoformat()}", severity=severity, risk_score=result.score, triggered_rules=codes,
                          first_seen_at=ctx.occurred_at, last_seen_at=ctx.occurred_at,
                          is_simulated=prov.is_simulated)
            self.db.add(alert)
        else:
            alert.event_count += 1
            alert.triggered_rules = sorted(set(alert.triggered_rules) | set(codes))
            alert.first_seen_at = min(alert.first_seen_at, ctx.occurred_at)
            alert.last_seen_at = max(alert.last_seen_at, ctx.occurred_at)
            alert.updated_at = utcnow()
            alert.is_simulated = alert.is_simulated and prov.is_simulated
            if result.score > alert.risk_score:
                alert.risk_score, alert.severity = result.score, severity
                lead = max(result.hits, key=lambda h: (SPECS[h.code].alert_always, h.contribution))
                alert.title = SPECS[lead.code].name
        await self.db.flush()
        self.db.add(AlertEvent(organization_id=self.org.id, alert_id=alert.id, subject_type=ctx.kind,
                               subject_id=ra.subject_id, assessment_id=ra.id))
        return alert.id



"""Per-organization rules and weights."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Principal
from app.core.errors import AppError, NotFound
from app.db.base import utcnow
from app.detection.context import RuleConfig
from app.detection.rules.catalog import CATALOG, SPECS
from app.detection.scoring import DEFAULT_WEIGHTS
from app.models import DetectionRule, Organization
from app.services import audit


async def ensure_rules(db: AsyncSession, org_id: uuid.UUID) -> None:
    existing = set(await db.scalars(select(DetectionRule.code)))
    for spec in CATALOG:
        if spec.code not in existing:
            db.add(DetectionRule(organization_id=org_id, code=spec.code, name=spec.name,
                                 description=spec.description, factor=spec.factor, applies_to=spec.applies_to,
                                 thresholds=spec.defaults()))
    await db.flush()


async def list_rules(db: AsyncSession) -> list[DetectionRule]:
    return list(await db.scalars(select(DetectionRule).order_by(DetectionRule.code)))


async def rule_configs(db: AsyncSession) -> list[RuleConfig]:
    return [RuleConfig(r.code, r.factor, r.applies_to, r.enabled, r.thresholds) for r in await list_rules(db)]


def weights_of(org: Organization) -> dict[str, int]:
    return DEFAULT_WEIGHTS | (org.settings.get("weights") or {})


async def update_rule(db: AsyncSession, who: Principal, code: str, *, enabled: bool | None,
                      thresholds: dict[str, float] | None, alert_always: bool | None) -> DetectionRule:
    rule = await db.scalar(select(DetectionRule).where(DetectionRule.code == code).with_for_update())
    if rule is None:
        raise NotFound("Detection rule not found")
    before = {"enabled": rule.enabled, "thresholds": dict(rule.thresholds)}
    merged = merge_thresholds(code, rule.thresholds, thresholds, alert_always)
    rule.thresholds = merged
    if enabled is not None:
        rule.enabled = enabled
    after = {"enabled": rule.enabled, "thresholds": merged}
    if after != before:
        rule.version += 1
        rule.updated_by, rule.updated_at = who.user_id, utcnow()
        await audit.by(db, who, "rule.updated", "detection_rule", code, before=before, after=after)
    await db.commit()
    return rule


def merge_thresholds(code: str, current: dict[str, Any], changes: dict[str, float] | None,
                     alert_always: bool | None) -> dict[str, Any]:
    """Validate a change against the rule's limits and return the resulting thresholds."""
    merged: dict[str, Any] = dict(current)
    allowed = {t.key: t for t in SPECS[code].thresholds}
    for key, value in (changes or {}).items():
        spec = allowed.get(key)
        if spec is None:
            raise AppError(f"Unknown threshold '{key}' for {code}", code="invalid_threshold", status_code=422)
        if not spec.minimum <= value <= spec.maximum:
            raise AppError(f"{spec.label} must be between {spec.minimum:g} and {spec.maximum:g}",
                           code="invalid_threshold", status_code=422)
        if (key.startswith(("window", "quiet")) or key in ("count", "failures")) and value != int(value):
            raise AppError(f"{spec.label} must be a whole number", code="invalid_threshold", status_code=422)
        merged[key] = value
    if alert_always is not None:
        merged["alert_always"] = alert_always
    return merged


async def update_weights(db: AsyncSession, who: Principal, weights: dict[str, int]) -> dict[str, int]:
    before = weights_of(who.organization)
    who.organization.settings = {**who.organization.settings, "weights": weights}
    await audit.by(db, who, "weights.updated", "organization", who.org_id, before=before, after=weights)
    await db.commit()
    return weights

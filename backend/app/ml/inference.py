"""Loads active models and scores feature vectors. Model output never changes the rule score."""

from __future__ import annotations

import asyncio
import io
import uuid
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.security import sha256_hex
from app.ml.features import vector
from app.models import ModelVersion
from app.services import files

log = get_logger("fraudshield.ml")
_cache: OrderedDict[uuid.UUID, dict[str, Any]] = OrderedDict()
_CACHE_SIZE = 32


@dataclass(slots=True)
class Prediction:
    version_id: uuid.UUID
    algorithm: str
    score: float  # 0-1, higher is more unusual; a relative indicator, not a probability
    is_anomaly: bool


def score_matrix(bundle: dict[str, Any], x: np.ndarray) -> np.ndarray:
    """0-1 scores. 0.5 is the decision threshold for both algorithms."""
    if bundle["algorithm"] == "isolation_forest":
        raw = -bundle["model"].decision_function(x) - bundle["cutoff"]
        return 1 / (1 + np.exp(-raw / bundle["scale"]))
    return bundle["model"].predict_proba(x)[:, 1]


def _load(path: Path, expected_sha: str) -> dict[str, Any]:
    data = path.read_bytes()
    # joblib files can execute code when loaded, so only a file we wrote and hashed is accepted.
    if sha256_hex(data) != expected_sha:
        raise ValueError("model artifact hash mismatch")
    return joblib.load(io.BytesIO(data))  # load exactly the bytes that were verified


async def _bundle(db: AsyncSession, mv: ModelVersion) -> dict[str, Any] | None:
    if mv.id in _cache:
        _cache.move_to_end(mv.id)
        return _cache[mv.id]
    path = get_settings().model_dir / mv.artifact_path
    try:
        await files.restore(db, path)
        bundle = await asyncio.to_thread(_load, path, mv.artifact_sha256)
    except (OSError, ValueError) as exc:
        log.error("model could not be loaded; continuing with rules only",
                  extra={"fields": {"model_version": str(mv.id), "error": str(exc)}})
        return None
    _cache[mv.id] = bundle
    while len(_cache) > _CACHE_SIZE:
        _cache.popitem(last=False)
    return bundle


async def predict(db: AsyncSession, features: dict[str, float]) -> list[Prediction]:
    out = []
    for mv in await db.scalars(select(ModelVersion).where(ModelVersion.is_active.is_(True))):
        bundle = await _bundle(db, mv)
        if bundle is None:
            continue
        score = float(score_matrix(bundle, np.array([vector(features, mv.feature_names)]))[0])
        out.append(Prediction(mv.id, mv.algorithm, round(score, 4), score >= 0.5))
    return out

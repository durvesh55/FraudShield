"""Model training and evaluation on stored assessments.

* Isolation Forest is unsupervised. Labels are used only to measure it, never to fit it.
* Logistic Regression is refused until enough labelled examples of both classes exist.
* Evaluation uses the most recent 30% of events, which the model never saw.
"""

from __future__ import annotations

import asyncio
import io
import uuid
from typing import Any

import joblib
import numpy as np
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Principal
from app.core.config import get_settings
from app.core.errors import AppError, NotFound
from app.core.security import sha256_hex
from app.ml.features import FEATURE_NAMES, vector
from app.ml.inference import score_matrix
from app.models import Alert, AlertEvent, ModelVersion, RiskAssessment, Transaction
from app.repositories.analytics import SYNTHETIC_NOTE, confusion
from app.services import audit, files

MIN_ROWS = 200
MIN_FRAUD, MIN_NORMAL = 30, 100
HOLDOUT = 0.3
RESOLUTION_LABEL = {"true_positive": 1, "false_positive": 0, "benign": 0}


async def load_dataset(db: AsyncSession) -> list[tuple[uuid.UUID, dict[str, float], int | None]]:
    """(transaction id, features, label) in time order. An analyst's verdict outranks the simulator label."""
    rows = (await db.execute(
        select(Transaction.id, RiskAssessment.features, Transaction.sim_label, func.max(Alert.resolution))
        .join(RiskAssessment, RiskAssessment.subject_id == Transaction.id)
        .outerjoin(AlertEvent, AlertEvent.subject_id == Transaction.id)
        .outerjoin(Alert, (Alert.id == AlertEvent.alert_id) & (Alert.status == "resolved"))
        .where(RiskAssessment.subject_type == "transaction")
        .group_by(Transaction.id, RiskAssessment.features, Transaction.sim_label, Transaction.occurred_at)
        .order_by(Transaction.occurred_at, Transaction.id))).all()
    out = []
    for tid, features, sim, resolution in rows:
        if not features:
            continue
        label = RESOLUTION_LABEL.get(resolution or "")
        if label is None and sim:
            label = int(sim == "fraud")
        out.append((tid, features, label))
    return out


def fit(algorithm: str, x: np.ndarray, y: np.ndarray, contamination: float) -> dict[str, Any]:
    # Imported on first use: it doubles the start-up time, which matters on hosts that sleep when idle.
    from sklearn.ensemble import IsolationForest
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    if algorithm == "isolation_forest":
        model = IsolationForest(n_estimators=200, contamination="auto", random_state=42, n_jobs=1).fit(x)
        raw = -model.decision_function(x)
        cutoff = float(np.quantile(raw, 1 - contamination))
        return {"algorithm": algorithm, "model": model, "cutoff": cutoff, "scale": float(raw.std() / 2 or 1.0)}
    model = make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced", max_iter=1000))
    known = y >= 0
    model.fit(x[known], y[known])
    return {"algorithm": algorithm, "model": model}


def evaluate(bundle: dict[str, Any], x: np.ndarray, y: np.ndarray, ids: list[uuid.UUID]) -> dict[str, Any]:
    known = y >= 0
    fraud, normal = int((y == 1).sum()), int((y == 0).sum())
    base: dict[str, Any] = {"holdout_rows": len(y), "holdout_fraud": fraud, "holdout_normal": normal,
                            "note": SYNTHETIC_NOTE}
    if not fraud or not normal:
        return base | {"available": False, "reason": "The holdout period does not contain both fraud and normal "
                                                     "labels, so precision and recall cannot be measured."}
    scores = score_matrix(bundle, x)
    pred = scores >= 0.5
    m = confusion(int((pred & (y == 1)).sum()), int((pred & (y == 0)).sum()),
                  int((~pred & (y == 1)).sum()), int((~pred & (y == 0)).sum()))
    fp = np.where(pred & (y == 0) & known)[0]
    worst = fp[np.argsort(-scores[fp])][:10]
    return base | m | {"available": True, "false_positives": [
        {"transaction_id": str(ids[i]), "score": round(float(scores[i]), 4)} for i in worst]}


def _train(algorithm: str, data, contamination: float) -> tuple[bytes, dict[str, Any], int]:
    x = np.array([vector(f, FEATURE_NAMES) for _, f, _ in data])
    y = np.array([-1 if lab is None else lab for _, _, lab in data])
    ids = [i for i, _, _ in data]
    split = int(len(data) * (1 - HOLDOUT))
    bundle = fit(algorithm, x[:split], y[:split], contamination)
    metrics = evaluate(bundle, x[split:], y[split:], ids[split:])
    buf = io.BytesIO()
    joblib.dump(bundle, buf)
    return buf.getvalue(), metrics, split


def _write(path, blob: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(blob)


async def train(db: AsyncSession, org_id: uuid.UUID, algorithm: str, contamination: float,
                who: Principal | None = None) -> ModelVersion:
    data = await load_dataset(db)
    if len(data) < MIN_ROWS:
        raise AppError(f"Training needs at least {MIN_ROWS} scored transactions; this organization has {len(data)}",
                       code="insufficient_data", status_code=409)
    if algorithm == "logistic_regression":
        seen = [lab for _, _, lab in data[:int(len(data) * (1 - HOLDOUT))]]
        fraud, normal = seen.count(1), seen.count(0)
        if fraud < MIN_FRAUD or normal < MIN_NORMAL:
            raise AppError(
                f"Supervised training needs {MIN_FRAUD} fraud and {MIN_NORMAL} normal labels in the training "
                f"period; found {fraud} and {normal}", code="insufficient_labels", status_code=409)
    blob, metrics, rows = await asyncio.to_thread(_train, algorithm, data, contamination)

    await db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('model:' || :org, 0))"),
                     {"org": str(org_id)})
    version = (await db.scalar(select(func.max(ModelVersion.version)).where(
        ModelVersion.algorithm == algorithm)) or 0) + 1
    rel = f"{org_id}/{algorithm}-v{version}-{uuid.uuid4().hex[:8]}.joblib"
    path = get_settings().model_dir / rel
    await asyncio.to_thread(_write, path, blob)
    await files.keep(db, org_id, path)
    mv = ModelVersion(
        id=uuid.uuid4(), organization_id=org_id, algorithm=algorithm, version=version, training_rows=rows,
        params={"contamination": contamination, "n_estimators": 200} if algorithm == "isolation_forest"
        else {"class_weight": "balanced"},
        feature_names=FEATURE_NAMES, metrics=metrics, artifact_path=rel, artifact_sha256=sha256_hex(blob),
        trained_by=who.user_id if who else None)
    db.add(mv)
    await db.flush()
    if who:
        await audit.by(db, who, "model.trained", "model_version", mv.id, algorithm=algorithm, version=version)
    await db.commit()
    return mv


async def get(db: AsyncSession, model_id: uuid.UUID) -> ModelVersion:
    mv = await db.scalar(select(ModelVersion).where(ModelVersion.id == model_id))
    if mv is None:
        raise NotFound("Model version not found")
    return mv


async def set_active(db: AsyncSession, model_id: uuid.UUID, active: bool, who: Principal | None) -> ModelVersion:
    mv = await get(db, model_id)
    if active:
        await db.execute(update(ModelVersion).where(ModelVersion.algorithm == mv.algorithm,
                                                    ModelVersion.id != mv.id).values(is_active=False))
    mv.is_active = active
    if who:
        await audit.by(db, who, "model.activated" if active else "model.deactivated", "model_version", mv.id,
                       algorithm=mv.algorithm, version=mv.version)
    await db.commit()
    return mv

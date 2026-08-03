"""Scores every region with the currently trained model and persists InvestmentScore rows.

Run via `flask score-regions`, separate from `flask train-model` so scores can be refreshed
monthly as new Zillow data lands without retraining the model each time.
"""

import numpy as np
import pandas as pd
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.extensions import db
from app.ml import model_registry
from app.ml.features import build_feature_frame
from app.models import InvestmentLabel, InvestmentScore

# Percentile-of-historical-outcomes thresholds for the Good/Neutral/Caution label. A score of
# 66 means "this region's predicted 12mo appreciation is better than ~66% of the historical
# (region, month) outcomes the model was trained on" -- not an absolute guarantee.
GOOD_THRESHOLD = 66
CAUTION_THRESHOLD = 33

TOP_FACTORS_COUNT = 5


def score_all_regions(model_artifact_path: str) -> int:
    artifact = model_registry.load(model_artifact_path)
    model = artifact["model"]
    fill_values = pd.Series(artifact["fill_values"])
    feature_columns: list[str] = artifact["feature_columns"]
    sorted_label_sample: np.ndarray = artifact["sorted_label_sample"]
    model_version = artifact["model_version"]

    features = build_feature_frame()
    latest_rows = features.sort_values("as_of_date").groupby("region_id", as_index=False).tail(1)

    X = latest_rows[feature_columns].fillna(fill_values)
    predictions = model.predict(X)

    top_factors = _top_factors(model, feature_columns)

    score_rows = []
    for (_, row), predicted_appreciation in zip(latest_rows.iterrows(), predictions):
        score = _percentile_score(predicted_appreciation, sorted_label_sample)
        score_rows.append(
            {
                "region_id": int(row["region_id"]),
                "as_of_date": row["as_of_date"].date(),
                "predicted_appreciation_12mo": float(predicted_appreciation),
                "score": score,
                "label": _label_for_score(score),
                "top_factors": top_factors,
                "model_version": model_version,
            }
        )

    _upsert_scores(score_rows)
    return len(score_rows)


def _percentile_score(prediction: float, sorted_label_sample: np.ndarray) -> float:
    rank = np.searchsorted(sorted_label_sample, prediction)
    return float(rank / len(sorted_label_sample) * 100)


def _label_for_score(score: float) -> InvestmentLabel:
    if score >= GOOD_THRESHOLD:
        return InvestmentLabel.GOOD
    if score < CAUTION_THRESHOLD:
        return InvestmentLabel.CAUTION
    return InvestmentLabel.NEUTRAL


def _top_factors(model, feature_columns: list[str]) -> list[dict]:
    """Global feature-importance ranking (not a per-region explanation -- the model doesn't
    produce per-instance attributions without a SHAP-style add-on this app doesn't include),
    but still a legitimate, honest summary of what the model weights most heavily overall."""
    importances = model.feature_importances_
    order = np.argsort(importances)[::-1][:TOP_FACTORS_COUNT]
    return [
        {"feature": feature_columns[i], "contribution": float(importances[i])}
        for i in order
    ]


def _upsert_scores(rows: list[dict]) -> None:
    if not rows:
        return
    stmt = pg_insert(InvestmentScore.__table__).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["region_id", "as_of_date", "model_version"],
        set_={
            "predicted_appreciation_12mo": stmt.excluded.predicted_appreciation_12mo,
            "score": stmt.excluded.score,
            "label": stmt.excluded.label,
            "top_factors": stmt.excluded.top_factors,
        },
    )
    db.session.execute(stmt)
    db.session.commit()

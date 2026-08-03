"""Trains the investment-appreciation model and persists it only if it beats a naive baseline.

Run via `flask train-model`. Deliberately simple: one RandomForestRegressor, one chronological
train/test split, one baseline comparison gate. No hyperparameter search, no model
versioning system beyond a timestamp string -- not warranted at this data volume/scope.
"""

import time
from dataclasses import dataclass
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error

from app.ml.features import (
    FEATURE_COLUMNS,
    LABEL_COLUMN,
    LABEL_HORIZON_MONTHS,
    build_feature_frame,
    split_labeled_rows,
)

# Reserve the most recent 20% of labeled dates for testing, never a random row sample --
# adjacent months share ~11 of 12 label-window months, so a random split would leak near-
# duplicate outcomes between train and test (see the plan doc).
TEST_FRACTION_BY_DATE = 0.2

# Keep a bounded sample of training labels in the artifact so scoring.py can convert a raw
# prediction into a percentile-based 0-100 score without needing DB access at score time.
LABEL_SAMPLE_SIZE = 20_000


@dataclass
class TrainResult:
    model_mae: float
    baseline_mae: float
    saved: bool
    model_version: str
    training_start: str
    training_end: str
    holdout_start: str
    holdout_end: str


def run(model_artifact_path: str) -> TrainResult:
    features = build_feature_frame()
    labeled, _ = split_labeled_rows(features)

    train_df, test_df = _chronological_split(labeled)

    fill_values = train_df[FEATURE_COLUMNS].median()
    X_train = train_df[FEATURE_COLUMNS].fillna(fill_values)
    X_test = test_df[FEATURE_COLUMNS].fillna(fill_values)
    y_train = train_df[LABEL_COLUMN]
    y_test = test_df[LABEL_COLUMN]

    model = make_model()
    model.fit(X_train, y_train)

    model_mae = mean_absolute_error(y_test, model.predict(X_test))

    # Naive baseline: assume the next 12 months repeat the trailing 12 months. A model that
    # can't beat "nothing changes" isn't worth shipping as an investment signal.
    baseline_predictions = test_df["trailing_12mo_appreciation"].fillna(
        fill_values["trailing_12mo_appreciation"]
    )
    baseline_mae = mean_absolute_error(y_test, baseline_predictions)

    beats_baseline = model_mae < baseline_mae
    model_version = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())

    training_start = train_df["as_of_date"].min().date().isoformat()
    training_end = train_df["as_of_date"].max().date().isoformat()
    holdout_start = test_df["as_of_date"].min().date().isoformat()
    holdout_end = test_df["as_of_date"].max().date().isoformat()
    if beats_baseline:
        _save_artifact(
            model,
            fill_values,
            y_train,
            model_version,
            model_artifact_path,
            validation={
                "model_mae": model_mae,
                "baseline_mae": baseline_mae,
                "training_start": training_start,
                "training_end": training_end,
                "holdout_start": holdout_start,
                "holdout_end": holdout_end,
                "training_rows": int(len(train_df)),
                "holdout_rows": int(len(test_df)),
                "embargo_months": LABEL_HORIZON_MONTHS,
            },
        )

    return TrainResult(
        model_mae=model_mae,
        baseline_mae=baseline_mae,
        saved=beats_baseline,
        model_version=model_version,
        training_start=training_start,
        training_end=training_end,
        holdout_start=holdout_start,
        holdout_end=holdout_end,
    )


def _chronological_split(labeled: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return chronological train/test periods separated by the label horizon.

    A feature row dated T uses appreciation through T + 12 months as its target.  If the
    test period begins at O, rows after O - 12 months have targets that would not have been
    observable at O.  Excluding them prevents overlapping future outcomes from leaking into
    reported validation performance.
    """
    test_start = pd.Timestamp(labeled["as_of_date"].quantile(1 - TEST_FRACTION_BY_DATE))
    train_end = test_start - pd.DateOffset(months=LABEL_HORIZON_MONTHS)
    train_df = labeled[labeled["as_of_date"] <= train_end]
    test_df = labeled[labeled["as_of_date"] >= test_start]
    if train_df.empty or test_df.empty:
        raise RuntimeError("Insufficient history for an embargoed chronological validation split.")
    return train_df, test_df


def make_model() -> RandomForestRegressor:
    """Return the production tree ensemble used for both forecasting and backtests."""
    return RandomForestRegressor(
        n_estimators=300, max_depth=8, min_samples_leaf=20, n_jobs=-1, random_state=42
    )


def _save_artifact(
    model,
    fill_values: pd.Series,
    y_train: pd.Series,
    model_version: str,
    path: str,
    validation: dict,
) -> None:
    label_sample = np.sort(
        y_train.sample(min(LABEL_SAMPLE_SIZE, len(y_train)), random_state=42).to_numpy()
    )

    artifact = {
        "model": model,
        "feature_columns": FEATURE_COLUMNS,
        "fill_values": fill_values.to_dict(),
        "sorted_label_sample": label_sample,
        "model_version": model_version,
        "validation": validation,
    }
    artifact_path = Path(path)
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, artifact_path)

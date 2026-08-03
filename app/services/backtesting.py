"""Leakage-safe walk-forward validation and ZIP/listing appreciation forecasts."""

from __future__ import annotations

import time
from datetime import date
from decimal import Decimal

import numpy as np
import pandas as pd
from flask import current_app
from sklearn.metrics import mean_absolute_error

from app.extensions import db
from app.ml import model_registry
from app.ml.features import FEATURE_COLUMNS, LABEL_COLUMN, build_feature_frame, split_labeled_rows
from app.ml.train import make_model
from app.models import (
    AppreciationBacktestResult,
    AppreciationBacktestRun,
    Listing,
    ListingForecast,
    Region,
    RegionLevel,
)

HORIZON_MONTHS = 12
BACKTEST_ORIGINS = 3
MODEL_TYPE = "RandomForestRegressor"


def run_walk_forward_backtest(origins: int = BACKTEST_ORIGINS) -> AppreciationBacktestRun:
    """Evaluate tree models at several historical dates using only then-known outcomes.

    A row at date T has a 12-month forward label, therefore training for an origin O stops at
    O - 12 months. This embargo prevents labels that would not yet have existed at O from
    leaking into the historical forecast.
    """
    features = build_feature_frame()
    labeled, _ = split_labeled_rows(features)
    dates = np.array(sorted(labeled["as_of_date"].drop_duplicates()))
    origin_positions = np.linspace(int(len(dates) * 0.65), len(dates) - 1, origins, dtype=int)
    all_results: list[dict] = []
    fold_metrics: list[dict] = []
    version = f"backtest-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}"

    for position in np.unique(origin_positions):
        origin = pd.Timestamp(dates[position])
        train_df = _training_rows_for_origin(labeled, origin)
        test_df = labeled[labeled["as_of_date"] == origin]
        if train_df.empty or test_df.empty:
            continue
        fill_values = train_df[FEATURE_COLUMNS].median()
        model = make_model()
        model.fit(train_df[FEATURE_COLUMNS].fillna(fill_values), train_df[LABEL_COLUMN])
        predicted = model.predict(test_df[FEATURE_COLUMNS].fillna(fill_values))
        baseline = test_df["trailing_12mo_appreciation"].fillna(
            fill_values["trailing_12mo_appreciation"]
        ).to_numpy()
        actual = test_df[LABEL_COLUMN].to_numpy()
        fold_metrics.append(
            {
                "origin": origin.date().isoformat(),
                "train_rows": int(len(train_df)),
                "test_rows": int(len(test_df)),
                "mae": float(mean_absolute_error(actual, predicted)),
                "baseline_mae": float(mean_absolute_error(actual, baseline)),
            }
        )
        for (_, row), estimate, outcome, naive in zip(test_df.iterrows(), predicted, actual, baseline):
            all_results.append(
                {
                    "region_id": int(row["region_id"]),
                    "as_of_date": origin.date(),
                    "predicted_appreciation": float(estimate),
                    "actual_appreciation": float(outcome),
                    "baseline_prediction": float(naive),
                    "absolute_error": float(abs(estimate - outcome)),
                    "direction_correct": bool((estimate >= 0) == (outcome >= 0)),
                }
            )
    if not all_results:
        raise RuntimeError("Insufficient historical data for a 12-month walk-forward backtest.")

    result_frame = pd.DataFrame(all_results)
    run = AppreciationBacktestRun(
        model_version=version,
        model_type=MODEL_TYPE,
        horizon_months=HORIZON_MONTHS,
        evaluation_start=result_frame["as_of_date"].min(),
        evaluation_end=result_frame["as_of_date"].max(),
        sample_count=len(result_frame),
        mae=float(result_frame["absolute_error"].mean()),
        baseline_mae=float(
            (result_frame["baseline_prediction"] - result_frame["actual_appreciation"])
            .abs()
            .mean()
        ),
        directional_accuracy=float(result_frame["direction_correct"].mean()),
        details={"folds": fold_metrics, "embargo_months": HORIZON_MONTHS},
    )
    db.session.add(run)
    db.session.flush()
    db.session.add_all([AppreciationBacktestResult(run_id=run.id, **row) for row in all_results])
    db.session.commit()
    return run


def _training_rows_for_origin(labeled: pd.DataFrame, origin: pd.Timestamp) -> pd.DataFrame:
    """Select only labels that would have been available on a historical forecast date."""
    train_cutoff = origin - pd.DateOffset(months=HORIZON_MONTHS)
    return labeled[labeled["as_of_date"] <= train_cutoff]


def forecast_listing(listing: Listing) -> ListingForecast:
    """Forecast a live ZIP or run an honest historical ZIP backtest for one listing."""
    region = _listing_region(listing)
    requested_date = listing.listed_on
    row = _forecast_feature_row(region, requested_date)
    if pd.notna(row[LABEL_COLUMN]):
        return _backtest_historical_listing(listing, region, row)
    if not latest_backtest_beats_baseline():
        raise RuntimeError(
            "The latest walk-forward backtest did not beat the trend baseline, so model-driven "
            "listing forecasts are currently withheld. Review Backtests and refresh data before "
            "using this signal. Historical listings with a known 12-month outcome can still be "
            "backtested using only information available at their listing date."
        )

    artifact = model_registry.load(current_app.config["MODEL_ARTIFACT_PATH"])
    feature_columns: list[str] = artifact["feature_columns"]
    feature_row = pd.DataFrame([row[feature_columns].astype(float).to_dict()])
    predicted = float(
        artifact["model"].predict(feature_row.fillna(pd.Series(artifact["fill_values"])))[0]
    )
    return _persist_listing_forecast(
        listing, region, row, predicted, artifact["model_version"]
    )


def _backtest_historical_listing(
    listing: Listing, region: Region, row: pd.Series
) -> ListingForecast:
    """Fit a point-in-time tree model for an old listing and persist its later ZIP outcome."""
    origin = pd.Timestamp(row["as_of_date"])
    features = build_feature_frame()
    labeled, _ = split_labeled_rows(features)
    train_df = _training_rows_for_origin(labeled, origin)
    if train_df.empty:
        raise RuntimeError("There is not enough earlier market history to backtest this listing date.")
    fill_values = train_df[FEATURE_COLUMNS].median()
    model = make_model()
    model.fit(train_df[FEATURE_COLUMNS].fillna(fill_values), train_df[LABEL_COLUMN])
    feature_row = pd.DataFrame([row[FEATURE_COLUMNS].astype(float).to_dict()])
    predicted = float(model.predict(feature_row.fillna(fill_values))[0])
    model_version = f"listing-backtest-{origin:%Y%m%d}-rf300d8"
    return _persist_listing_forecast(listing, region, row, predicted, model_version)


def _persist_listing_forecast(
    listing: Listing,
    region: Region,
    row: pd.Series,
    predicted: float,
    model_version: str,
) -> ListingForecast:
    as_of = row["as_of_date"].date()
    actual_zip = row[LABEL_COLUMN]
    actual_zip = float(actual_zip) if pd.notna(actual_zip) else None
    expected_price = Decimal(str(round(float(listing.list_price) * (1 + predicted), 2)))
    actual_market_price = (
        Decimal(str(round(float(listing.list_price) * (1 + actual_zip), 2)))
        if actual_zip is not None
        else None
    )
    actual_sale = listing.actual_sale_price
    actual_property = (
        float(actual_sale / listing.list_price - 1)
        if actual_sale is not None and listing.list_price
        else None
    )
    existing = db.session.scalar(
        db.select(ListingForecast).where(
            ListingForecast.listing_id == listing.id,
            ListingForecast.as_of_date == as_of,
            ListingForecast.model_version == model_version,
        )
    )
    forecast = existing or ListingForecast(
        listing_id=listing.id,
        region_id=region.id,
        as_of_date=as_of,
        model_version=model_version,
    )
    forecast.predicted_appreciation = predicted
    forecast.expected_market_price = expected_price
    forecast.actual_zip_appreciation = actual_zip
    forecast.actual_market_price = actual_market_price
    forecast.actual_property_appreciation = actual_property
    forecast.actual_sale_price = actual_sale
    if existing is None:
        db.session.add(forecast)
    db.session.commit()
    return forecast


def latest_backtest_beats_baseline() -> bool:
    """Only deploy listing forecasts when the most recent full walk-forward run is superior."""
    run = db.session.scalar(
        db.select(AppreciationBacktestRun).order_by(AppreciationBacktestRun.created_at.desc())
    )
    return bool(run and run.mae < run.baseline_mae)


def _forecast_feature_row(region: Region, requested_date: date | None) -> pd.Series:
    features = build_feature_frame(region_ids=[region.id])
    if requested_date:
        features = features[features["as_of_date"] <= pd.Timestamp(requested_date)]
    if features.empty:
        raise ValueError("No Zillow history is available for this listing date and region.")
    return features.sort_values("as_of_date").iloc[-1]


def _listing_region(listing: Listing) -> Region:
    if listing.region and listing.region.region_level == RegionLevel.ZIP:
        return listing.region
    if listing.postal_code:
        region = db.session.scalar(
            db.select(Region).where(
                Region.region_level == RegionLevel.ZIP, Region.name == listing.postal_code[:5]
            )
        )
        if region:
            return region
    if listing.region:
        return listing.region
    raise ValueError("Link this listing to a ZIP region or provide a ZIP code before forecasting.")

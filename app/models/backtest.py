"""Persisted out-of-sample appreciation backtests and listing forecast reports."""

from datetime import datetime

from app.extensions import db


class AppreciationBacktestRun(db.Model):
    """One leakage-safe walk-forward evaluation of the appreciation model."""

    __tablename__ = "appreciation_backtest_runs"

    id = db.Column(db.Integer, primary_key=True)
    model_version = db.Column(db.String(64), nullable=False)
    model_type = db.Column(db.String(64), nullable=False)
    horizon_months = db.Column(db.Integer, nullable=False, default=12)
    evaluation_start = db.Column(db.Date, nullable=False)
    evaluation_end = db.Column(db.Date, nullable=False)
    sample_count = db.Column(db.Integer, nullable=False)
    mae = db.Column(db.Float, nullable=False)
    baseline_mae = db.Column(db.Float, nullable=False)
    directional_accuracy = db.Column(db.Float, nullable=False)
    details = db.Column(db.JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    results = db.relationship(
        "AppreciationBacktestResult", back_populates="run", cascade="all, delete-orphan"
    )


class AppreciationBacktestResult(db.Model):
    """A dated prediction and later-observed outcome inside one backtest run."""

    __tablename__ = "appreciation_backtest_results"
    __table_args__ = (
        db.UniqueConstraint("run_id", "region_id", "as_of_date", name="uq_backtest_result"),
    )

    id = db.Column(db.Integer, primary_key=True)
    run_id = db.Column(db.Integer, db.ForeignKey("appreciation_backtest_runs.id"), nullable=False)
    region_id = db.Column(db.Integer, db.ForeignKey("regions.id"), nullable=False, index=True)
    as_of_date = db.Column(db.Date, nullable=False)
    predicted_appreciation = db.Column(db.Float, nullable=False)
    actual_appreciation = db.Column(db.Float, nullable=False)
    baseline_prediction = db.Column(db.Float, nullable=False)
    absolute_error = db.Column(db.Float, nullable=False)
    direction_correct = db.Column(db.Boolean, nullable=False)

    run = db.relationship("AppreciationBacktestRun", back_populates="results")
    region = db.relationship("Region")


class ListingForecast(db.Model):
    """A reproducible ZIP-market forecast attached to a user-tracked property."""

    __tablename__ = "listing_forecasts"
    __table_args__ = (
        db.UniqueConstraint(
            "listing_id", "as_of_date", "model_version", name="uq_listing_forecast"
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    listing_id = db.Column(db.Integer, db.ForeignKey("listings.id"), nullable=False, index=True)
    region_id = db.Column(db.Integer, db.ForeignKey("regions.id"), nullable=False)
    as_of_date = db.Column(db.Date, nullable=False)
    horizon_months = db.Column(db.Integer, nullable=False, default=12)
    model_version = db.Column(db.String(64), nullable=False)
    predicted_appreciation = db.Column(db.Float, nullable=False)
    expected_market_price = db.Column(db.Numeric(12, 2), nullable=False)
    actual_zip_appreciation = db.Column(db.Float, nullable=True)
    actual_market_price = db.Column(db.Numeric(12, 2), nullable=True)
    actual_property_appreciation = db.Column(db.Float, nullable=True)
    actual_sale_price = db.Column(db.Numeric(12, 2), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    listing = db.relationship("Listing", back_populates="forecasts")
    region = db.relationship("Region")

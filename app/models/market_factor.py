"""Time-series economic/market data points, from any ingested source."""

import enum

from app.extensions import db


class FactorSource(str, enum.Enum):
    ZILLOW = "zillow"
    FRED = "fred"
    CENSUS = "census"
    BPS = "bps"
    BLS = "bls"
    FHFA = "fhfa"
    HUD = "hud"
    HMDA = "hmda"
    FEMA = "fema"


class MarketFactor(db.Model):
    """A single (region, indicator, date) -> value observation.

    Deliberately one tidy "long" table for every indicator from every source, rather than a
    table per indicator. Zillow's ZHVI, FRED's mortgage rate, and Census's median household
    income all land here with different `series_code`s -- adding a new indicator is a config
    change in the relevant ingestion module, never a migration.
    """

    __tablename__ = "market_factors"
    __table_args__ = (
        db.UniqueConstraint(
            "region_id", "source", "series_code", "as_of_date", name="uq_market_factor_point"
        ),
        db.Index("ix_market_factor_lookup", "region_id", "source", "series_code"),
    )

    id = db.Column(db.Integer, primary_key=True)

    region_id = db.Column(db.Integer, db.ForeignKey("regions.id"), nullable=False)
    region = db.relationship("Region", back_populates="market_factors")

    source = db.Column(
        db.Enum(FactorSource, values_callable=lambda enum_cls: [e.value for e in enum_cls]),
        nullable=False,
    )

    # e.g. "ZHVI", "MORTGAGE30US", "CAUR" (CA unemployment), "B19013_001E" (ACS median income).
    series_code = db.Column(db.String(64), nullable=False)

    as_of_date = db.Column(db.Date, nullable=False)
    value = db.Column(db.Float, nullable=False)

    # e.g. "usd", "percent", "index". Free text -- purely for display, not computed on.
    unit = db.Column(db.String(32))

    def __repr__(self) -> str:
        return f"<MarketFactor {self.source.value}:{self.series_code} region={self.region_id} {self.as_of_date}={self.value}>"

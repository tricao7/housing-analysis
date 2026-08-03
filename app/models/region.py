"""Geographic regions that market data and investment scores are attached to."""

import enum

from app.extensions import db


class RegionLevel(str, enum.Enum):
    """The four granularities Zillow publishes ZHVI at, plus a synthetic COUNTRY row.

    COUNTRY is not a Zillow region level per se -- Zillow's Metro export includes a single
    "United States" row, which we promote to its own level because it's used both as the
    national FRED benchmark and as a normalization anchor in the ML feature pipeline.
    """

    COUNTRY = "country"
    STATE = "state"
    METRO = "metro"
    COUNTY = "county"
    ZIP = "zip"


class Region(db.Model):
    """A place (state/metro/county/country) that market factors and scores attach to.

    Geography joins differ by level -- see app/services/data_sources/zillow.py for how each
    is populated:
      * county: `fips` is an exact, always-populated Census join key.
      * state: has no FIPS/abbreviation in Zillow's export; backfilled from the static
        us_states reference table at ingestion time.
      * metro: cannot be reliably joined to county rows (~75% name-match rate against
        Zillow's own data), so it stands alone with only Zillow ZHVI plus inherited
        state-level FRED/Census context -- there is no `parent_region_id` here by design.
    """

    __tablename__ = "regions"

    id = db.Column(db.Integer, primary_key=True)

    # ZIPs inherit their metro's context and link back to it for the drill-down experience.
    parent_region_id = db.Column(db.Integer, db.ForeignKey("regions.id"), nullable=True, index=True)
    parent_region = db.relationship(
        "Region", remote_side="Region.id", back_populates="child_regions"
    )
    child_regions = db.relationship("Region", back_populates="parent_region")

    # Zillow's own RegionID, kept so re-running ingestion can upsert idempotently.
    zillow_region_id = db.Column(db.Integer, unique=True, nullable=False, index=True)

    region_level = db.Column(
        db.Enum(
            RegionLevel, values_callable=lambda enum_cls: [e.value for e in enum_cls]
        ),
        nullable=False,
        index=True,
    )
    name = db.Column(db.String(255), nullable=False)

    state_abbr = db.Column(db.String(2), index=True)
    state_fips = db.Column(db.String(2))
    county_fips = db.Column(db.String(3))

    # 5-digit state_fips + county_fips, populated for county-level regions only.
    # This is the direct join key into Census ACS geography (state:{fips}+county:{fips}).
    fips = db.Column(db.String(5), unique=True, index=True)

    # Zillow's SizeRank column -- smaller is bigger/more prominent. Useful for sorting
    # region pickers without a separate popularity metric.
    size_rank = db.Column(db.Integer)

    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)
    updated_at = db.Column(
        db.DateTime,
        server_default=db.func.now(),
        onupdate=db.func.now(),
        nullable=False,
    )

    market_factors = db.relationship(
        "MarketFactor", back_populates="region", cascade="all, delete-orphan"
    )
    investment_scores = db.relationship(
        "InvestmentScore", back_populates="region", cascade="all, delete-orphan"
    )
    listings = db.relationship("Listing", back_populates="region")
    saved_areas = db.relationship("SavedArea", back_populates="region", cascade="all, delete-orphan")
    area_snapshots = db.relationship("AreaSnapshot", back_populates="region", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<Region {self.region_level.value}:{self.name}>"

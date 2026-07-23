"""Loads the local Zillow ZHVI CSVs into Region and MarketFactor rows.

Must run before app/services/data_sources/fred.py or census.py, since those attach
MarketFactor rows to Region rows this module creates. Re-running is safe/idempotent: both
Regions and MarketFactors are upserted on their natural keys (Zillow's RegionID, and
region+source+series+date respectively), so a fresh Zillow export can be re-ingested to
pick up revisions without creating duplicates.

Column shape differs by file (verified against the actual CSVs, not assumed):
  * State:  RegionName is the full state name; no FIPS/abbreviation at all.
  * Metro:  one row has RegionType == "country" (RegionName "United States") -- promoted to
            its own Region level -- the rest are RegionType == "msa". Carries a state
            abbreviation (StateName) but no FIPS.
  * County: carries State (abbreviation), Metro (a CBSA name -- NOT used as a join key, see
            the plan doc for why), StateCodeFIPS, and MunicipalCodeFIPS -- an exact,
            always-populated Census join key once concatenated.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.extensions import db
from app.models import FactorSource, Region, RegionLevel
from app.services.data_sources._common import upsert_market_factors
from app.services.data_sources.reference.us_states import FIPS_BY_ABBR, US_STATES

_DATE_COLUMN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_UPSERT_BATCH_SIZE = 5000


@dataclass
class IngestSummary:
    regions_upserted: int = 0
    factors_upserted: int = 0
    files: list[str] = field(default_factory=list)


def ingest(data_dir: Path, progress=None) -> IngestSummary:
    """Parse all three Zillow CSVs in `data_dir` and upsert Region + MarketFactor rows.

    `progress`, if given, is called with short status strings (wired to click.echo by the
    CLI command) so a ~1M-row load isn't silent.
    """

    summary = IngestSummary()

    for filename, builder in (
        ("State_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv", _state_regions),
        ("Metro_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv", _metro_and_country_regions),
        ("County_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv", _county_regions),
    ):
        path = data_dir / filename
        df = pd.read_csv(path, dtype={"StateCodeFIPS": str, "MunicipalCodeFIPS": str})
        _log(progress, f"Read {len(df)} rows from {filename}")

        region_rows, factor_source_df = builder(df)

        summary.files.append(filename)
        region_id_by_zillow_id = _upsert_regions(region_rows)
        summary.regions_upserted += len(region_rows)

        factor_rows = _build_market_factor_rows(factor_source_df, region_id_by_zillow_id)
        summary.factors_upserted += upsert_market_factors(factor_rows, progress)

    return summary


def _log(progress, message: str) -> None:
    if progress is not None:
        progress(message)


def _date_columns(df: pd.DataFrame) -> list[str]:
    return [c for c in df.columns if _DATE_COLUMN.match(c)]


def _state_regions(df: pd.DataFrame) -> tuple[list[dict], pd.DataFrame]:
    rows = []
    for _, row in df.iterrows():
        abbr, fips = US_STATES.get(row["RegionName"], (None, None))
        rows.append(
            {
                "zillow_region_id": int(row["RegionID"]),
                "region_level": RegionLevel.STATE,
                "name": row["RegionName"],
                "state_abbr": abbr,
                "state_fips": fips,
                "county_fips": None,
                "fips": None,
                "size_rank": int(row["SizeRank"]),
            }
        )
    return rows, df


def _metro_and_country_regions(df: pd.DataFrame) -> tuple[list[dict], pd.DataFrame]:
    rows = []
    for _, row in df.iterrows():
        is_country = row["RegionType"] == "country"
        abbr = None if pd.isna(row["StateName"]) else row["StateName"]
        rows.append(
            {
                "zillow_region_id": int(row["RegionID"]),
                "region_level": RegionLevel.COUNTRY if is_country else RegionLevel.METRO,
                "name": row["RegionName"],
                "state_abbr": abbr,
                "state_fips": FIPS_BY_ABBR.get(abbr) if abbr else None,
                "county_fips": None,
                "fips": None,
                "size_rank": int(row["SizeRank"]),
            }
        )
    return rows, df


def _county_regions(df: pd.DataFrame) -> tuple[list[dict], pd.DataFrame]:
    rows = []
    for _, row in df.iterrows():
        state_fips = row["StateCodeFIPS"]
        county_fips = row["MunicipalCodeFIPS"]
        rows.append(
            {
                "zillow_region_id": int(row["RegionID"]),
                "region_level": RegionLevel.COUNTY,
                "name": row["RegionName"],
                "state_abbr": row["State"],
                "state_fips": state_fips,
                "county_fips": county_fips,
                "fips": f"{state_fips}{county_fips}",
                "size_rank": int(row["SizeRank"]),
            }
        )
    return rows, df


def _upsert_regions(rows: list[dict]) -> dict[int, int]:
    """Upsert Region rows in batches, then return {zillow_region_id: Region.id} for all of them."""
    zillow_ids = [r["zillow_region_id"] for r in rows]
    updatable_cols = ("region_level", "name", "state_abbr", "state_fips", "county_fips", "fips", "size_rank")

    for start in range(0, len(rows), _UPSERT_BATCH_SIZE):
        batch = rows[start : start + _UPSERT_BATCH_SIZE]
        stmt = pg_insert(Region.__table__).values(batch)
        stmt = stmt.on_conflict_do_update(
            index_elements=["zillow_region_id"],
            set_={col: getattr(stmt.excluded, col) for col in updatable_cols},
        )
        db.session.execute(stmt)
    db.session.commit()

    found = db.session.execute(
        db.select(Region.zillow_region_id, Region.id).where(Region.zillow_region_id.in_(zillow_ids))
    ).all()
    return {zid: rid for zid, rid in found}


def _build_market_factor_rows(df: pd.DataFrame, region_id_by_zillow_id: dict[int, int]) -> list[dict]:
    date_cols = _date_columns(df)
    id_cols = [c for c in df.columns if c not in date_cols]

    long_df = df.melt(id_vars=id_cols, value_vars=date_cols, var_name="as_of_date", value_name="value")
    long_df = long_df.dropna(subset=["value"])

    long_df["region_id"] = long_df["RegionID"].astype(int).map(region_id_by_zillow_id)
    long_df["as_of_date"] = pd.to_datetime(long_df["as_of_date"]).dt.date

    return [
        {
            "region_id": region_id,
            "source": FactorSource.ZILLOW,
            "series_code": "ZHVI",
            "as_of_date": as_of_date,
            "value": float(value),
            "unit": "usd",
        }
        for region_id, as_of_date, value in zip(
            long_df["region_id"], long_df["as_of_date"], long_df["value"]
        )
    ]

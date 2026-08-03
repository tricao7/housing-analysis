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
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.extensions import db
from app.models import FactorSource, Region, RegionLevel
from app.services.data_sources._common import upsert_market_factors
from app.services.data_sources.reference.us_states import FIPS_BY_ABBR, US_STATES

_DATE_COLUMN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_UPSERT_BATCH_SIZE = 5000
_FACTOR_DATE_CHUNK_SIZE = 12


@dataclass
class IngestSummary:
    regions_upserted: int = 0
    factors_upserted: int = 0
    files: list[str] = field(default_factory=list)


def ingest(
    data_dir: Path,
    rent_data_dir: Path | None = None,
    progress=None,
    trailing_months: int | None = None,
) -> IngestSummary:
    """Parse all three Zillow CSVs in `data_dir` and upsert Region + MarketFactor rows.

    `progress`, if given, is called with short status strings (wired to click.echo by the
    CLI command) so a ~1M-row load isn't silent.
    """

    summary = IngestSummary()

    for filename, builder in (
        ("State_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv", _state_regions),
        ("Metro_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv", _metro_and_country_regions),
        ("County_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv", _county_regions),
        ("Zip_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv", _zip_regions),
    ):
        path = data_dir / filename
        if not path.exists():
            _log(progress, f"Skipping missing Zillow file: {filename}")
            continue
        df = pd.read_csv(path, dtype={"StateCodeFIPS": str, "MunicipalCodeFIPS": str})
        _log(progress, f"Read {len(df)} rows from {filename}")

        region_rows, factor_source_df = builder(df)

        summary.files.append(filename)
        region_id_by_zillow_id = _upsert_regions(region_rows)
        summary.regions_upserted += len(region_rows)

        if builder is _zip_regions:
            _link_zip_parents(factor_source_df, region_id_by_zillow_id, progress)

        summary.factors_upserted += _upsert_factor_frame(
            factor_source_df, region_id_by_zillow_id, "ZHVI", progress, trailing_months
        )

    # ZORI files are optional public inputs. They share Zillow's region identifiers, so they
    # enrich the same Region rows without changing the scoring/data model.
    if rent_data_dir and rent_data_dir.exists():
        for path in sorted(rent_data_dir.glob("*.csv")):
            builder = _builder_for_rent_file(path.name)
            if builder is None:
                _log(progress, f"Skipping unrecognized Zillow rent file: {path.name}")
                continue
            df = pd.read_csv(path, dtype={"StateCodeFIPS": str, "MunicipalCodeFIPS": str})
            _log(progress, f"Read {len(df)} rows from {path.name}")
            region_rows, factor_source_df = builder(df)
            summary.files.append(path.name)
            region_id_by_zillow_id = _upsert_regions(region_rows)
            summary.regions_upserted += len(region_rows)
            if builder is _zip_regions:
                _link_zip_parents(factor_source_df, region_id_by_zillow_id, progress)
            summary.factors_upserted += _upsert_factor_frame(
                factor_source_df, region_id_by_zillow_id, "ZORI", progress, trailing_months
            )

    _link_region_hierarchy(progress)

    return summary


def reconcile_geography(data_dir: Path, progress=None) -> int:
    """Repair region metadata and parent links without remelting historical observations."""
    path = data_dir / "Zip_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv"
    if not path.exists():
        raise FileNotFoundError(f"ZIP Zillow file is missing: {path}")
    frame = pd.read_csv(path, usecols=lambda column: column in {
        "RegionID", "SizeRank", "RegionName", "RegionType", "StateName", "State", "Metro"
    })
    rows, _ = _zip_regions(frame)
    region_id_by_zillow_id = _upsert_regions(rows)
    _link_zip_parents(frame, region_id_by_zillow_id, progress)
    _link_region_hierarchy(progress)
    _log(progress, f"Reconciled {len(rows):,} ZIP regions")
    return len(rows)


def _log(progress, message: str) -> None:
    if progress is not None:
        progress(message)


def _date_columns(df: pd.DataFrame) -> list[str]:
    return [c for c in df.columns if _DATE_COLUMN.match(c)]


def _builder_for_rent_file(filename: str):
    """Choose a geography parser for an official Zillow ZORI export filename."""
    name = filename.lower()
    if name.startswith("metro_"):
        return _metro_and_country_regions
    if name.startswith("zip_"):
        return _zip_regions
    if name.startswith("state_"):
        return _state_regions
    if name.startswith("county_"):
        return _county_regions
    return None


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
                "region_level": (
                    RegionLevel.COUNTRY if is_country else RegionLevel.METRO
                ),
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


def _zip_regions(df: pd.DataFrame) -> tuple[list[dict], pd.DataFrame]:
    rows = []
    for _, row in df.iterrows():
        raw_state = row.get("State") or row.get("StateName")
        if isinstance(raw_state, str) and len(raw_state) == 2:
            abbr, fips = raw_state, FIPS_BY_ABBR.get(raw_state)
        else:
            abbr, fips = US_STATES.get(raw_state, (None, None))
        rows.append(
            {
                "zillow_region_id": int(row["RegionID"]),
                "region_level": RegionLevel.ZIP,
                "name": row["RegionName"],
                "state_abbr": abbr,
                "state_fips": fips,
                "county_fips": None,
                "fips": None,
                "size_rank": int(row["SizeRank"]),
            }
        )
    return rows, df


def _upsert_regions(rows: list[dict]) -> dict[int, int]:
    """Upsert Region rows in batches, then return {zillow_region_id: Region.id} for all of them."""
    zillow_ids = [r["zillow_region_id"] for r in rows]
    updatable_cols = (
        "region_level",
        "name",
        "state_abbr",
        "state_fips",
        "county_fips",
        "fips",
        "size_rank",
    )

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
        db.select(Region.zillow_region_id, Region.id).where(
            Region.zillow_region_id.in_(zillow_ids)
        )
    ).all()
    return {zid: rid for zid, rid in found}


def _link_zip_parents(
    zip_frame: pd.DataFrame, region_id_by_zillow_id: dict[int, int], progress=None
) -> None:
    """Attach ZIP rows to their exact Zillow metro when the export supplies a metro name.

    Zillow does not provide a stable CBSA identifier in the ZIP file, so we intentionally
    use the provider's own metro label plus state abbreviation. Unmatched ZIPs remain valid
    standalone regions rather than being assigned to an uncertain parent.
    """
    if "Metro" not in zip_frame or "State" not in zip_frame:
        return
    metros = db.session.execute(
        db.select(Region.id, Region.name, Region.state_abbr).where(
            Region.region_level == RegionLevel.METRO
        )
    ).all()
    metro_id_by_key = {(name, state): region_id for region_id, name, state in metros}
    primary_city_matches: dict[str, list[int]] = {}
    for region_id, name, _ in metros:
        primary_city_matches.setdefault(name.split(",", 1)[0], []).append(region_id)
    updates = []
    for zillow_id, metro_name, state in zip(
        zip_frame["RegionID"], zip_frame["Metro"], zip_frame["State"]
    ):
        if pd.isna(metro_name) or pd.isna(state):
            continue
        parent_id = metro_id_by_key.get((metro_name, state))
        if parent_id is None:
            primary_city = metro_name.split(",", 1)[0].split("-", 1)[0]
            candidates = primary_city_matches.get(primary_city, [])
            parent_id = candidates[0] if len(candidates) == 1 else None
        child_id = region_id_by_zillow_id.get(int(zillow_id))
        if parent_id and child_id:
            updates.append({"region_id": child_id, "parent_region_id": parent_id})
    if updates:
        db.session.execute(
            text("UPDATE regions SET parent_region_id = :parent_region_id WHERE id = :region_id"),
            updates,
        )
        db.session.commit()
    _log(progress, f"Linked {len(updates):,} ZIP regions to Zillow metro parents")


def _link_region_hierarchy(progress=None) -> None:
    """Complete the reliable public geography links used for navigation and context.

    States are children of the national Zillow row; metros and counties use their provider
    state abbreviation. ZIPs are handled separately because Zillow supplies their metro label.
    Multi-state metros retain Zillow's primary state as their browsing parent while their
    own `state_abbr` remains available as context.
    """
    country_id = db.session.scalar(
        db.select(Region.id).where(Region.region_level == RegionLevel.COUNTRY)
    )
    if country_id:
        db.session.execute(
            text("UPDATE regions SET parent_region_id = :parent_id WHERE region_level = 'state'"),
            {"parent_id": country_id},
        )
    db.session.execute(
        text(
            """
            UPDATE regions AS child
            SET parent_region_id = parent.id
            FROM regions AS parent
            WHERE child.region_level IN ('metro', 'county')
              AND parent.region_level = 'state'
              AND child.state_abbr = parent.state_abbr
            """
        )
    )
    db.session.commit()
    _log(progress, "Linked country, state, metro, and county navigation hierarchy")


def _build_market_factor_rows(
    df: pd.DataFrame, region_id_by_zillow_id: dict[int, int], series_code: str
) -> list[dict]:
    date_cols = _date_columns(df)
    id_cols = [c for c in df.columns if c not in date_cols]

    long_df = df.melt(
        id_vars=id_cols, value_vars=date_cols, var_name="as_of_date", value_name="value"
    )
    long_df = long_df.dropna(subset=["value"])

    long_df["region_id"] = long_df["RegionID"].astype(int).map(region_id_by_zillow_id)
    long_df["as_of_date"] = pd.to_datetime(long_df["as_of_date"]).dt.date

    return [
        {
            "region_id": region_id,
            "source": FactorSource.ZILLOW,
            "series_code": series_code,
            "as_of_date": as_of_date,
            "value": float(value),
            "unit": "usd",
        }
        for region_id, as_of_date, value in zip(
            long_df["region_id"], long_df["as_of_date"], long_df["value"]
        )
    ]


def _upsert_factor_frame(
    df: pd.DataFrame,
    region_id_by_zillow_id: dict[int, int],
    series_code: str,
    progress=None,
    trailing_months: int | None = None,
) -> int:
    """Melt and write Zillow observations in bounded date chunks.

    ZIP exports contain millions of observations. Restricting the melt to 12 monthly columns
    at a time keeps memory proportional to one year of data rather than the full history.
    """
    all_date_columns = _date_columns(df)
    date_columns = all_date_columns
    if trailing_months:
        date_columns = date_columns[-trailing_months:]
    id_columns = [column for column in df.columns if column not in all_date_columns]
    total = 0
    chunks = range(0, len(date_columns), _FACTOR_DATE_CHUNK_SIZE)
    total_chunks = (len(date_columns) + _FACTOR_DATE_CHUNK_SIZE - 1) // _FACTOR_DATE_CHUNK_SIZE
    for chunk_index, start in enumerate(chunks, start=1):
        date_chunk = date_columns[start : start + _FACTOR_DATE_CHUNK_SIZE]
        rows = _build_market_factor_rows(
            df[id_columns + date_chunk], region_id_by_zillow_id, series_code
        )
        total += upsert_market_factors(rows, progress=None)
        if progress and (chunk_index % 10 == 0 or chunk_index == total_chunks):
            progress(
                f"  upserted {series_code} date chunk {chunk_index}/{total_chunks} "
                f"({total:,} observations)"
            )
    return total

"""Pulls ACS 5-year estimate demographics from the US Census Bureau API.

Run `flask ingest-zillow` first -- state/county Regions (and their FIPS codes) must already
exist for this to attach anything. County matching uses the exact `Region.fips` join key;
state matching uses `Region.state_fips`. Metro-level regions get no Census data directly (see
the plan doc on why metro can't be reliably joined) -- their pages fall back to state context.

IMPORTANT for app/ml/features.py: ACS 5-year estimates for vintage `year` aren't published
until roughly a year after `year` ends, but we store `as_of_date` as Dec 31 of `year` itself
(the natural label for "what this estimate describes"). The feature pipeline must apply its
own publish-lag offset when deciding what was actually knowable as of a given training date --
this module intentionally does NOT bake a fake later date into `as_of_date`, since that would
misrepresent what the data itself describes.
"""

from dataclasses import dataclass
from datetime import date

import requests

from app.extensions import db
from app.models import FactorSource, Region, RegionLevel
from app.services.data_sources._common import upsert_market_factors

_ACS_URL_TEMPLATE = "https://api.census.gov/data/{year}/acs/acs5"

# ACS variable code -> (series_code we store, unit). A small, curated set matching what the
# app's stated goals need (population growth and income are investment-model inputs; rent
# supports a future rent-yield view) -- not an exhaustive ACS variable dump.
ACS_VARIABLES: dict[str, tuple[str, str]] = {
    "B01003_001E": ("POPULATION", "count"),
    "B19013_001E": ("MEDIAN_HOUSEHOLD_INCOME", "usd"),
    "B25064_001E": ("MEDIAN_GROSS_RENT", "usd"),
    "B25001_001E": ("HOUSING_UNITS", "count"),
    "B25002_003E": ("VACANT_HOUSING_UNITS", "count"),
    "B25003_003E": ("RENTER_OCCUPIED_UNITS", "count"),
}


@dataclass
class IngestSummary:
    factors_upserted: int = 0


def ingest(api_key: str, year: int, progress=None) -> IngestSummary:
    summary = IngestSummary()
    as_of = date(year, 12, 31)

    state_by_fips = _regions_by_key(RegionLevel.STATE, key_attr="state_fips")
    county_by_fips = _regions_by_key(RegionLevel.COUNTY, key_attr="fips")

    if progress:
        progress(f"Fetching ACS {year} 5-year state-level estimates...")
    state_rows = _fetch_acs(api_key, year, geography="for=state:*")
    summary.factors_upserted += _build_and_upsert(state_rows, state_by_fips, geo_fips_field="state", as_of=as_of, progress=progress)

    if progress:
        progress(f"Fetching ACS {year} 5-year county-level estimates...")
    county_rows = _fetch_acs(api_key, year, geography="for=county:*&in=state:*")
    summary.factors_upserted += _build_and_upsert(
        county_rows, county_by_fips, geo_fips_field=("state", "county"), as_of=as_of, progress=progress
    )

    return summary


def _regions_by_key(level: RegionLevel, key_attr: str) -> dict[str, int]:
    regions = db.session.execute(db.select(Region).where(Region.region_level == level)).scalars().all()
    return {getattr(r, key_attr): r.id for r in regions if getattr(r, key_attr)}


def _fetch_acs(api_key: str, year: int, geography: str) -> list[dict]:
    variables = ",".join(ACS_VARIABLES.keys())
    url = f"{_ACS_URL_TEMPLATE.format(year=year)}?get=NAME,{variables}&{geography}&key={api_key}"
    response = requests.get(url, timeout=60)
    response.raise_for_status()
    payload = response.json()

    header, *data_rows = payload
    return [dict(zip(header, row)) for row in data_rows]


def _build_and_upsert(rows: list[dict], region_by_fips: dict[str, int], geo_fips_field, as_of: date, progress) -> int:
    factor_rows = []
    for row in rows:
        if isinstance(geo_fips_field, tuple):
            fips = "".join(row[field] for field in geo_fips_field)
        else:
            fips = row[geo_fips_field]

        region_id = region_by_fips.get(fips)
        if region_id is None:
            continue  # Census returns some geographies (e.g. Puerto Rico municipios) we don't track

        for acs_var, (series_code, unit) in ACS_VARIABLES.items():
            raw_value = row.get(acs_var)
            if raw_value is None or float(raw_value) < 0:  # ACS uses negative sentinels for suppressed data
                continue
            factor_rows.append(
                {
                    "region_id": region_id,
                    "source": FactorSource.CENSUS,
                    "series_code": series_code,
                    "as_of_date": as_of,
                    "value": float(raw_value),
                    "unit": unit,
                }
            )

    return upsert_market_factors(factor_rows, progress)

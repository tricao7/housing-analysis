"""Pulls national and state-level indicators from the FRED (Federal Reserve Economic Data) API.

Run `flask ingest-zillow` first -- this attaches every series to Region rows that module
creates (the country row for national series, state rows via state_abbr for state series).

Series IDs are FRED's own identifiers, not something this app invents. The default set below
covers what the app's stated goals need (a national mortgage-rate benchmark for the lender
comparison, plus broad macro context for the investment model); state unemployment uses
FRED's documented LAUS naming convention of `<2-letter USPS abbreviation>UR` (e.g. `CAUR`,
`TXUR`). If a series ID turns out to be wrong or discontinued, `_fetch_observations` returns
None and that one series is skipped with a warning rather than aborting the whole run --
verify against https://fred.stlouisfed.org/ if `ingest-fred` reports a skipped series.
"""

from dataclasses import dataclass, field
from datetime import date

import requests

from app.extensions import db
from app.models import FactorSource, Region, RegionLevel
from app.services.data_sources._common import upsert_market_factors

_OBSERVATIONS_URL = "https://api.stlouisfed.org/fred/series/observations"
_MISSING_VALUE_SENTINEL = "."  # FRED's marker for a gap in the series

# National indicators, attached to the country-level Region.
NATIONAL_SERIES: dict[str, str] = {
    "MORTGAGE30US": "percent",  # 30-year fixed mortgage rate -- the lender-comparison benchmark
    "MORTGAGE15US": "percent",  # 15-year fixed mortgage rate
    "UNRATE": "percent",  # national unemployment rate
    "CPIAUCSL": "index",  # CPI, all urban consumers (inflation)
    "FEDFUNDS": "percent",  # effective federal funds rate
}

STATE_UNEMPLOYMENT_SERIES_SUFFIX = "UR"


@dataclass
class IngestSummary:
    factors_upserted: int = 0
    series_fetched: list[str] = field(default_factory=list)
    series_skipped: list[str] = field(default_factory=list)


def ingest(api_key: str, series_codes: list[str] | None = None, progress=None) -> IngestSummary:
    """Pull `series_codes` (or the built-in default set) into MarketFactor rows.

    When `series_codes` is explicitly passed (via `flask ingest-fred --series ...`), only
    those national series are pulled -- state unemployment auto-attachment is a default-set
    behavior, not something a custom series list should trigger by surprise.
    """
    summary = IngestSummary()

    country = db.session.execute(
        db.select(Region).where(Region.region_level == RegionLevel.COUNTRY)
    ).scalar_one_or_none()
    if country is None:
        raise RuntimeError("No country-level Region found -- run `flask ingest-zillow` first.")

    codes = series_codes or list(NATIONAL_SERIES.keys())
    for code in codes:
        unit = NATIONAL_SERIES.get(code)
        summary.factors_upserted += _ingest_series(api_key, code, country.id, unit, progress, summary)

    if series_codes is None:
        states = db.session.execute(
            db.select(Region).where(Region.region_level == RegionLevel.STATE, Region.state_abbr.isnot(None))
        ).scalars().all()
        for state in states:
            code = f"{state.state_abbr}{STATE_UNEMPLOYMENT_SERIES_SUFFIX}"
            summary.factors_upserted += _ingest_series(api_key, code, state.id, "percent", progress, summary)

    return summary


def _ingest_series(api_key: str, series_code: str, region_id: int, unit: str | None, progress, summary: IngestSummary) -> int:
    observations = _fetch_observations(api_key, series_code)
    if observations is None:
        summary.series_skipped.append(series_code)
        if progress:
            progress(f"  WARNING: FRED series '{series_code}' could not be fetched -- skipping")
        return 0

    rows = [
        {
            "region_id": region_id,
            "source": FactorSource.FRED,
            "series_code": series_code,
            "as_of_date": date.fromisoformat(obs["date"]),
            "value": float(obs["value"]),
            "unit": unit,
        }
        for obs in observations
        if obs.get("value") != _MISSING_VALUE_SENTINEL
    ]

    summary.series_fetched.append(series_code)
    if progress:
        progress(f"  {series_code}: {len(rows)} observations")
    return upsert_market_factors(rows, progress=None)


def _fetch_observations(api_key: str, series_code: str) -> list[dict] | None:
    response = requests.get(
        _OBSERVATIONS_URL,
        params={"series_id": series_code, "api_key": api_key, "file_type": "json"},
        timeout=30,
    )
    if response.status_code != 200:
        return None
    return response.json().get("observations")

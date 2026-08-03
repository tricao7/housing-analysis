"""Ingest documented official public-data extracts into the shared factor store.

The underlying agencies publish different formats and release schedules.  To keep refreshes
auditable and reproducible, large nationwide extracts are placed under ``data/public/<source>/``
before ingestion.  Every adapter accepts a compact, documented CSV schema and records an
unavailable/partial status when a file is absent instead of fabricating data.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd
import requests
from flask import current_app

from app.extensions import db
from app.models import CoverageStatus, FactorSource, Region, RegionLevel
from app.services.data_sources._common import upsert_market_factors
from app.services.data_sources.provenance import record_coverage


@dataclass
class IngestSummary:
    source: str
    factors_upserted: int = 0
    regions_matched: int = 0
    latest_observation: date | None = None
    warning: str | None = None


_SOURCE_SPECS: dict[str, dict] = {
    "bps": {
        "factor_source": FactorSource.BPS,
        "required": {"as_of_date", "permits_total"},
        "series": {
            "permits_total": ("BPS_PERMITS_TOTAL", "units"),
            "permits_single_family": ("BPS_PERMITS_SINGLE_FAMILY", "units"),
            "permits_multifamily": ("BPS_PERMITS_MULTIFAMILY", "units"),
            "permit_valuation": ("BPS_PERMIT_VALUATION", "usd"),
        },
    },
    "bls": {
        "factor_source": FactorSource.BLS,
        "required": {"as_of_date", "unemployment_rate"},
        "series": {
            "unemployment_rate": ("BLS_UNEMPLOYMENT_RATE", "percent"),
            "employment": ("BLS_EMPLOYMENT", "people"),
            "labor_force": ("BLS_LABOR_FORCE", "people"),
        },
    },
    "fhfa": {
        "factor_source": FactorSource.FHFA,
        "required": {"as_of_date", "hpi"},
        "series": {"hpi": ("FHFA_HPI", "index")},
    },
    "hud": {
        "factor_source": FactorSource.HUD,
        "required": {"as_of_date"},
        "series": {
            "fmr_0br": ("HUD_FMR_0BR", "usd"),
            "fmr_1br": ("HUD_FMR_1BR", "usd"),
            "fmr_2br": ("HUD_FMR_2BR", "usd"),
            "fmr_3br": ("HUD_FMR_3BR", "usd"),
            "fmr_4br": ("HUD_FMR_4BR", "usd"),
        },
    },
    "hmda": {
        "factor_source": FactorSource.HMDA,
        "required": {"as_of_date"},
        "series": {
            "applications": ("HMDA_APPLICATIONS", "loans"),
            "originations": ("HMDA_ORIGINATIONS", "loans"),
            "denial_rate": ("HMDA_DENIAL_RATE", "percent"),
            "purchase_share": ("HMDA_PURCHASE_SHARE", "percent"),
            "refinance_share": ("HMDA_REFINANCE_SHARE", "percent"),
            "lender_count": ("HMDA_LENDER_COUNT", "lenders"),
        },
    },
    "fema": {
        "factor_source": FactorSource.FEMA,
        "required": {"as_of_date"},
        "series": {
            "risk_score": ("FEMA_RISK_SCORE", "index"),
            "expected_annual_loss": ("FEMA_EXPECTED_ANNUAL_LOSS", "usd"),
            "social_vulnerability": ("FEMA_SOCIAL_VULNERABILITY", "index"),
            "community_resilience": ("FEMA_COMMUNITY_RESILIENCE", "index"),
        },
    },
}


def ingest_all(data_dir: str | Path, progress=None) -> dict[str, IngestSummary]:
    return {source: ingest(source, data_dir, progress=progress) for source in _SOURCE_SPECS}


def ingest(source: str, data_dir: str | Path, progress=None) -> IngestSummary:
    """Load the newest CSV from a public-source cache directory, safely and idempotently.

    Accepted columns are lower-case snake case.  Geography is selected by one of: ``zip``,
    ``county_fips`` (five digits), or ``state_fips``.  FHFA/HUD data can therefore attach at
    ZIP level while BPS/BLS/HMDA/FEMA attach cleanly to counties/states.
    """
    if source not in _SOURCE_SPECS:
        raise ValueError(f"Unsupported public source: {source}")
    csv_files = sorted(Path(data_dir, source).glob("*.csv"), key=lambda path: path.stat().st_mtime)
    if not csv_files:
        if source == "hud" and current_app.config["HUD_API_TOKEN"]:
            return _ingest_target_hud_api()
        warning = f"No official {source.upper()} CSV found in {Path(data_dir, source)}."
        record_coverage(source, status=CoverageStatus.UNAVAILABLE, warning=warning)
        return IngestSummary(source=source, warning=warning)
    path = csv_files[-1]
    frame = _normalize_columns(pd.read_csv(path, dtype=str))
    spec = _SOURCE_SPECS[source]
    missing = spec["required"] - set(frame.columns)
    if missing:
        warning = f"{path.name} is missing required columns: {', '.join(sorted(missing))}."
        record_coverage(source, status=CoverageStatus.ERROR, warning=warning)
        return IngestSummary(source=source, warning=warning)
    rows, region_ids, latest = _factor_rows(frame, spec)
    count = upsert_market_factors(rows, progress=progress)
    status = CoverageStatus.AVAILABLE if count else CoverageStatus.PARTIAL
    warning = None if count else "No rows matched existing state, county, or ZIP regions."
    record_coverage(
        source,
        status=status,
        latest_observation_date=latest,
        region_count=len(region_ids),
        warning=warning,
    )
    return IngestSummary(source, count, len(region_ids), latest, warning)


def _ingest_target_hud_api() -> IngestSummary:
    """Fetch FMRs for the three selected California counties when a HUD token is configured.

    A nationwide HUD run should use the official annual CSV extract.  The API fallback is
    deliberately bounded so a routine refresh does not issue thousands of public API calls.
    """
    records = []
    headers = {"Authorization": f"Bearer {current_app.config['HUD_API_TOKEN']}"}
    for county_fips in ("06037", "06059", "06073"):
        response = requests.get(
            f"https://www.huduser.gov/hudapi/public/fmr/data/{county_fips}99999",
            headers=headers,
            timeout=30,
        )
        response.raise_for_status()
        payload = response.json().get("data", {})
        if isinstance(payload, list):
            payload = payload[0] if payload else {}
        records.append(
            {
                "county_fips": county_fips,
                "as_of_date": f"{payload.get('year', date.today().year)}-01-01",
                "fmr_0br": payload.get("fmr_0"),
                "fmr_1br": payload.get("fmr_1"),
                "fmr_2br": payload.get("fmr_2"),
                "fmr_3br": payload.get("fmr_3"),
                "fmr_4br": payload.get("fmr_4"),
            }
        )
    rows, region_ids, latest = _factor_rows(pd.DataFrame(records), _SOURCE_SPECS["hud"])
    count = upsert_market_factors(rows)
    warning = "HUD API fallback refreshed the three targeted California counties; load the annual official CSV for nationwide coverage."
    record_coverage(
        "hud",
        status=CoverageStatus.PARTIAL,
        latest_observation_date=latest,
        region_count=len(region_ids),
        warning=warning,
    )
    return IngestSummary("hud", count, len(region_ids), latest, warning)


def _normalize_columns(frame: pd.DataFrame) -> pd.DataFrame:
    normalized = frame.copy()
    normalized.columns = [
        str(column).strip().lower().replace(" ", "_").replace("-", "_") for column in normalized.columns
    ]
    aliases = {
        "date": "as_of_date",
        "year": "as_of_date",
        "county": "county_fips",
        "county_code": "county_fips",
        "countyfips": "county_fips",
        "state": "state_fips",
        "state_code": "state_fips",
        "statefips": "state_fips",
        "zipcode": "zip",
        "zip_code": "zip",
        "fmr_2": "fmr_2br",
        "fmr2": "fmr_2br",
        "hpi_index": "hpi",
        "unemployment": "unemployment_rate",
        "unemployment_pct": "unemployment_rate",
    }
    return normalized.rename(columns={key: value for key, value in aliases.items() if key in normalized})


def _factor_rows(frame: pd.DataFrame, spec: dict) -> tuple[list[dict], set[int], date | None]:
    regions = db.session.execute(
        db.select(Region.id, Region.region_level, Region.name, Region.fips, Region.state_fips)
    ).all()
    county_by_fips = {str(item.fips).zfill(5): item.id for item in regions if item.fips}
    state_by_fips = {
        str(item.state_fips).zfill(2): item.id
        for item in regions
        if item.region_level == RegionLevel.STATE and item.state_fips
    }
    zip_by_name = {
        str(item.name).zfill(5): item.id
        for item in regions
        if item.region_level == RegionLevel.ZIP
    }
    rows: list[dict] = []
    region_ids: set[int] = set()
    latest: date | None = None
    for item in frame.to_dict(orient="records"):
        region_id = _region_id(item, county_by_fips, state_by_fips, zip_by_name)
        as_of = _parse_date(item.get("as_of_date"))
        if region_id is None or as_of is None:
            continue
        for column, (series_code, unit) in spec["series"].items():
            value = _number(item.get(column))
            if value is None:
                continue
            rows.append(
                {
                    "region_id": region_id,
                    "source": spec["factor_source"],
                    "series_code": series_code,
                    "as_of_date": as_of,
                    "value": value,
                    "unit": unit,
                }
            )
            region_ids.add(region_id)
            latest = max(latest, as_of) if latest else as_of
    return rows, region_ids, latest


def _region_id(item: dict, county_by_fips: dict, state_by_fips: dict, zip_by_name: dict) -> int | None:
    if item.get("zip") not in (None, ""):
        return zip_by_name.get(str(item["zip"]).split(".")[0].zfill(5))
    if item.get("county_fips") not in (None, ""):
        return county_by_fips.get(str(item["county_fips"]).split(".")[0].zfill(5))
    if item.get("state_fips") not in (None, ""):
        return state_by_fips.get(str(item["state_fips"]).split(".")[0].zfill(2))
    return None


def _parse_date(value) -> date | None:
    if value in (None, ""):
        return None
    try:
        return pd.Timestamp(value).date()
    except (TypeError, ValueError):
        return None


def _number(value) -> float | None:
    if value in (None, "", ".", "NA", "N/A"):
        return None
    try:
        numeric = float(str(value).replace(",", "").replace("%", ""))
    except ValueError:
        return None
    return numeric if numeric >= 0 else None

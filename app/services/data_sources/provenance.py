"""Reusable source-coverage records for public-data ingestion and the UI."""

from __future__ import annotations

from datetime import date, datetime

from app.extensions import db
from app.models import CoverageStatus, DataSourceCoverage


SOURCE_CATALOG: dict[str, dict[str, str]] = {
    "zillow": {
        "cadence": "monthly",
        "license_label": "Public download",
        "source_url": "https://www.zillow.com/research/data/",
    },
    "fred": {
        "cadence": "weekly/monthly",
        "license_label": "FRED public API",
        "source_url": "https://fred.stlouisfed.org/",
    },
    "census": {
        "cadence": "annual",
        "license_label": "U.S. Census public API",
        "source_url": "https://www.census.gov/data/developers.html",
    },
    "bps": {
        "cadence": "monthly",
        "license_label": "U.S. Census public download",
        "source_url": "https://www.census.gov/construction/bps/",
    },
    "bls": {
        "cadence": "monthly",
        "license_label": "BLS public API",
        "source_url": "https://www.bls.gov/lau/",
    },
    "fhfa": {
        "cadence": "monthly/quarterly",
        "license_label": "FHFA public download",
        "source_url": "https://www.fhfa.gov/data/hpi/datasets",
    },
    "hud": {
        "cadence": "annual",
        "license_label": "HUD API / public download",
        "source_url": "https://www.huduser.gov/portal/datasets/fmr.html",
    },
    "hmda": {
        "cadence": "annual/weekly",
        "license_label": "CFPB/FFIEC public data",
        "source_url": "https://ffiec.cfpb.gov/data-publication/",
    },
    "fema": {
        "cadence": "release-driven",
        "license_label": "FEMA public data",
        "source_url": "https://www.fema.gov/nri",
    },
    "san_diego_gis": {
        "cadence": "source-updated",
        "license_label": "San Diego County public GIS",
        "source_url": "https://gis-public.sandiegocounty.gov/",
    },
    "los_angeles_gis": {
        "cadence": "source-updated",
        "license_label": "Los Angeles County public GIS",
        "source_url": "https://portal.assessor.lacounty.gov/",
    },
    "orange_county": {
        "cadence": "manual review",
        "license_label": "Orange County official availability",
        "source_url": "https://www.ocassessor.gov/page/property-information-and-parcel-maps",
    },
}


def record_coverage(
    source: str,
    *,
    series_code: str = "coverage",
    geography: str = "national",
    status: CoverageStatus = CoverageStatus.AVAILABLE,
    latest_observation_date: date | None = None,
    region_count: int = 0,
    warning: str | None = None,
    source_url: str | None = None,
) -> DataSourceCoverage:
    """Upsert the UI-facing source status; no source is silently treated as present."""
    catalog = SOURCE_CATALOG[source]
    existing = db.session.scalar(
        db.select(DataSourceCoverage).where(
            DataSourceCoverage.source == source,
            DataSourceCoverage.series_code == series_code,
            DataSourceCoverage.geography == geography,
        )
    )
    coverage = existing or DataSourceCoverage(
        source=source,
        series_code=series_code,
        geography=geography,
        cadence=catalog["cadence"],
        license_label=catalog["license_label"],
    )
    coverage.status = status
    coverage.source_url = source_url or catalog["source_url"]
    coverage.latest_observation_date = latest_observation_date
    coverage.refreshed_at = datetime.utcnow()
    coverage.region_count = region_count
    coverage.warning = warning
    if existing is None:
        db.session.add(coverage)
    db.session.commit()
    return coverage


def seed_expected_sources() -> None:
    """Make configured-but-not-yet-loaded public sources visible on the coverage page."""
    for source in SOURCE_CATALOG:
        if db.session.scalar(
            db.select(DataSourceCoverage.id).where(
                DataSourceCoverage.source == source,
                DataSourceCoverage.series_code == "coverage",
                DataSourceCoverage.geography == "national",
            )
        ):
            continue
        record_coverage(
            source,
            status=CoverageStatus.UNAVAILABLE,
            warning="Not refreshed yet." if source != "orange_county" else "No public API is integrated; use the official county portal.",
        )

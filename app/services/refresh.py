"""Refresh public market data and record exactly what happened for the UI."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from flask import current_app

from app.extensions import db
from app.models import CoverageStatus, DataRefreshRun, RefreshStatus
from app.services.data_sources.provenance import record_coverage


def refresh_market_data(census_year: int | None = None, retrain: bool = True) -> DataRefreshRun:
    """Run the supported public-source pipeline and persist an auditable outcome.

    FRED and Census are skipped—not treated as failures—when their API keys are absent. Zillow
    remains local-file based because the project intentionally does not scrape provider pages.
    """
    run = DataRefreshRun(status=RefreshStatus.RUNNING, sources={})
    db.session.add(run)
    db.session.commit()
    outcome: dict[str, dict] = {}
    _attempt(outcome, "zillow", _refresh_zillow)
    _attempt(outcome, "fred", _refresh_fred)
    _attempt(outcome, "census", lambda target: _refresh_census(target, census_year))
    _refresh_professional_sources(outcome)
    if outcome.get("zillow", {}).get("status") == "succeeded":
        _attempt(outcome, "analysis", lambda target: _retrain_and_score(target, retrain))
    else:
        outcome["analysis"] = {
            "status": "skipped",
            "reason": "Zillow refresh failed, so model analysis was not recomputed.",
        }
    failures = [name for name, result in outcome.items() if result.get("status") == "failed"]
    successes = [name for name, result in outcome.items() if result.get("status") == "succeeded"]
    status = RefreshStatus.SUCCEEDED if successes else RefreshStatus.FAILED
    run.finish(status, outcome, "; ".join(failures) if failures else None)
    db.session.commit()
    return run


def _attempt(outcome: dict[str, dict], source: str, action) -> None:
    try:
        action(outcome)
    except Exception as error:  # one public source must not hide successful source refreshes
        outcome[source] = {"status": "failed", "reason": str(error)}


def _refresh_zillow(outcome: dict[str, dict]) -> None:
    from app.services.data_sources import zillow

    summary = zillow.ingest(
        current_app.config["ZILLOW_DATA_DIR"],
        rent_data_dir=current_app.config["ZILLOW_RENT_DATA_DIR"],
        trailing_months=current_app.config["ZILLOW_REFRESH_MONTHS"],
    )
    outcome["zillow"] = {
        "status": "succeeded",
        "files": summary.files,
        "regions": summary.regions_upserted,
        "observations": summary.factors_upserted,
    }
    record_coverage("zillow", status=CoverageStatus.AVAILABLE, region_count=summary.regions_upserted)


def _refresh_fred(outcome: dict[str, dict]) -> None:
    api_key = current_app.config["FRED_API_KEY"]
    if not api_key:
        outcome["fred"] = {"status": "skipped", "reason": "FRED_API_KEY is not configured"}
        return
    from app.services.data_sources import fred

    summary = fred.ingest(api_key)
    outcome["fred"] = {"status": "succeeded", "observations": summary.factors_upserted}
    record_coverage("fred", status=CoverageStatus.AVAILABLE, region_count=len(summary.series_fetched))


def _refresh_census(outcome: dict[str, dict], census_year: int | None) -> None:
    api_key = current_app.config["CENSUS_API_KEY"]
    year = census_year or current_app.config["CENSUS_DEFAULT_YEAR"]
    if not api_key:
        outcome["census"] = {"status": "skipped", "reason": "CENSUS_API_KEY is not configured"}
        return
    from app.services.data_sources import census

    summary = census.ingest(api_key, year=year)
    outcome["census"] = {"status": "succeeded", "year": year, "observations": summary.factors_upserted}
    record_coverage("census", status=CoverageStatus.AVAILABLE, region_count=summary.factors_upserted)


def _refresh_professional_sources(outcome: dict[str, dict]) -> None:
    from app.services.data_sources import professional

    for source in ("bps", "bls", "fhfa", "hud", "hmda", "fema"):
        try:
            summary = professional.ingest(source, current_app.config["PUBLIC_DATA_DIR"])
        except Exception as error:
            outcome[source] = {"status": "failed", "reason": str(error)}
            continue
        outcome[source] = {
            "status": "succeeded" if summary.factors_upserted else "skipped",
            "observations": summary.factors_upserted,
            "regions": summary.regions_matched,
            "latest_observation": summary.latest_observation.isoformat()
            if summary.latest_observation
            else None,
            "reason": summary.warning,
        }


def _retrain_and_score(outcome: dict[str, dict], retrain: bool) -> None:
    if not retrain:
        outcome["analysis"] = {"status": "skipped", "reason": "retraining disabled"}
        return
    from app.ml import train
    from app.services.area_intelligence import refresh_area_snapshots
    from app.services import scoring

    result = train.run(current_app.config["MODEL_ARTIFACT_PATH"])
    artifact_path = current_app.config["MODEL_ARTIFACT_PATH"]
    if not result.saved and not Path(artifact_path).exists():
        outcome["analysis"] = {
            "status": "skipped",
            "reason": "The candidate model did not beat the baseline and no prior artifact exists.",
            "model_mae": round(result.model_mae, 5),
            "baseline_mae": round(result.baseline_mae, 5),
        }
        return
    scores = scoring.score_all_regions(artifact_path)
    area_snapshots = refresh_area_snapshots()
    outcome["analysis"] = {
        "status": "succeeded",
        "model_mae": round(result.model_mae, 5),
        "baseline_mae": round(result.baseline_mae, 5),
        "model_saved": result.saved,
        "regions_scored": scores,
        "metro_snapshots": area_snapshots,
        "completed_at": datetime.utcnow().isoformat(),
    }

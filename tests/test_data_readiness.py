"""Tests for conservative, decision-facing public-data readiness summaries."""


def _coverage(source, status):
    from app.models import DataSourceCoverage

    return DataSourceCoverage(
        source=source,
        series_code="coverage",
        geography="national",
        cadence="monthly",
        license_label="Public",
        status=status,
    )


def test_data_readiness_keeps_missing_coverage_explicit():
    from app.services.data_readiness import MARKET_SOURCE_KEYS, summarize_data_readiness

    readiness = summarize_data_readiness([])

    assert readiness.total_sources == len(MARKET_SOURCE_KEYS) == 9
    assert readiness.ready_sources == 0
    assert readiness.attention_sources == 0
    assert readiness.unassessed_sources == 9
    assert readiness.status_label == "Not fully evaluated"


def test_data_readiness_does_not_treat_partial_or_unavailable_sources_as_ready():
    from app.models import CoverageStatus
    from app.services.data_readiness import summarize_data_readiness

    readiness = summarize_data_readiness(
        [
            _coverage("zillow", CoverageStatus.AVAILABLE),
            _coverage("fred", CoverageStatus.PARTIAL),
            _coverage("census", CoverageStatus.ERROR),
            _coverage("bps", CoverageStatus.UNAVAILABLE),
            _coverage("bls", CoverageStatus.AVAILABLE),
            _coverage("bls", CoverageStatus.PARTIAL),
        ]
    )

    assert readiness.ready_sources == 1
    assert readiness.attention_sources == 4
    assert readiness.unassessed_sources == 4
    assert readiness.attention_source_keys == ("fred", "census", "bps", "bls")
    assert readiness.status_label == "Needs attention"

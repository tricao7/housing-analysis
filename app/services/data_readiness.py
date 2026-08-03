"""Read-only, source-level readiness summaries for decision-facing UI."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from app.models import CoverageStatus, DataSourceCoverage
from app.services.data_sources.provenance import SOURCE_CATALOG


# County GIS availability is useful for property research, but it is not a nationwide market
# signal. Keep the dashboard's market-data readiness statement precise.
MARKET_SOURCE_KEYS = (
    "zillow",
    "fred",
    "census",
    "bps",
    "bls",
    "fhfa",
    "hud",
    "hmda",
    "fema",
)


@dataclass(frozen=True)
class DataReadiness:
    """An honest source-level summary that does not infer availability from a job result."""

    total_sources: int
    ready_sources: int
    attention_sources: int
    unassessed_sources: int
    attention_source_keys: tuple[str, ...]

    @property
    def has_attention(self) -> bool:
        return bool(self.attention_sources or self.unassessed_sources)

    @property
    def status_label(self) -> str:
        if self.attention_sources:
            return "Needs attention"
        if self.unassessed_sources:
            return "Not fully evaluated"
        return "Ready"


def summarize_data_readiness(records: Iterable[DataSourceCoverage]) -> DataReadiness:
    """Reduce many coverage rows to one conservative status per market source.

    A source is ready only when at least one of its loaded coverage records is available and no
    record reports partial coverage or an error. Sources with no persisted coverage record stay
    explicitly unassessed rather than appearing healthy after an unrelated refresh succeeds.
    """
    records_by_source: dict[str, list[DataSourceCoverage]] = {key: [] for key in MARKET_SOURCE_KEYS}
    for record in records:
        if record.source in records_by_source:
            records_by_source[record.source].append(record)

    ready = 0
    attention: list[str] = []
    unassessed = 0
    for source in MARKET_SOURCE_KEYS:
        source_records = records_by_source[source]
        if not source_records:
            unassessed += 1
            continue
        statuses = {record.status for record in source_records}
        if CoverageStatus.ERROR in statuses or CoverageStatus.PARTIAL in statuses:
            attention.append(source)
        elif CoverageStatus.AVAILABLE in statuses:
            ready += 1
        else:
            attention.append(source)

    return DataReadiness(
        total_sources=len(MARKET_SOURCE_KEYS),
        ready_sources=ready,
        attention_sources=len(attention),
        unassessed_sources=unassessed,
        attention_source_keys=tuple(attention),
    )


def market_source_catalog() -> dict[str, dict[str, str]]:
    """Expose the constrained market-source catalog for documentation or future UI use."""
    return {key: SOURCE_CATALOG[key] for key in MARKET_SOURCE_KEYS}

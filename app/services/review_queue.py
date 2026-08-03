"""Prioritize private research and decision follow-up without hiding weak data coverage."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from app.extensions import db
from app.models import (
    ActionItem,
    ActionItemStatus,
    DataSourceCoverage,
    Listing,
    ListingDecisionStatus,
    SavedArea,
    SavedAreaStatus,
    User,
)
from app.services.rent_comps import RentCompSummary, criteria_from_policy, summarize_rent_comps

_TERMINAL_LISTING_STATES = {
    ListingDecisionStatus.ACQUIRED,
    ListingDecisionStatus.PASSED,
    ListingDecisionStatus.ARCHIVED,
}
_CADENCE_STALE_DAYS = {
    "weekly/monthly": 45,
    "monthly": 45,
    "monthly/quarterly": 120,
    "annual": 400,
    "annual/weekly": 400,
    "release-driven": 550,
    "source-updated": 120,
    "manual review": 365,
}


@dataclass(frozen=True)
class ReviewQueue:
    areas: list[dict]
    listings: list[dict]
    rental_comparables: list[dict]
    tasks: list[dict]
    sources: list[dict]

    @property
    def count(self) -> int:
        return (
            len(self.areas)
            + len(self.listings)
            + len(self.rental_comparables)
            + len(self.tasks)
            + len(self.sources)
        )


def build_review_queue(user: User, *, today: date | None = None, area_days: int = 30, listing_days: int = 14) -> ReviewQueue:
    """Return follow-up work; absent source data is an explicit queue item, never a pass."""
    today = today or date.today()
    return ReviewQueue(
        areas=_areas_due(user, today, area_days),
        listings=_listings_due(user, today, listing_days),
        rental_comparables=_rental_comparables_due(user, today),
        tasks=_tasks_due(user, today),
        sources=_sources_due(today),
    )


def _areas_due(user: User, today: date, review_days: int) -> list[dict]:
    cutoff = datetime.combine(today - timedelta(days=review_days), datetime.min.time())
    areas = db.session.execute(
        db.select(SavedArea)
        .where(SavedArea.user_id == user.id, SavedArea.status != SavedAreaStatus.ARCHIVED)
        .order_by(SavedArea.last_reviewed_at.asc().nulls_first())
    ).scalars().all()
    return [
        {
            "saved_area": area,
            "reason": "Never reviewed" if area.last_reviewed_at is None else f"Last reviewed {area.last_reviewed_at.date().isoformat()}",
        }
        for area in areas
        if area.last_reviewed_at is None or area.last_reviewed_at < cutoff
    ]


def _listings_due(user: User, today: date, review_days: int) -> list[dict]:
    cutoff = datetime.combine(today - timedelta(days=review_days), datetime.min.time())
    listings = db.session.execute(
        db.select(Listing).where(Listing.user_id == user.id).order_by(Listing.updated_at.desc())
    ).scalars().all()
    due: list[dict] = []
    for listing in listings:
        latest = listing.decisions[0] if listing.decisions else None
        if latest and latest.status in _TERMINAL_LISTING_STATES:
            continue
        if latest is None:
            due.append({"listing": listing, "reason": "No decision record yet"})
        elif latest.created_at < cutoff:
            due.append(
                {
                    "listing": listing,
                    "reason": f"Last decision was {latest.status.value.replace('_', ' ')} on {latest.created_at.date().isoformat()}",
                }
            )
    return due


def _sources_due(today: date) -> list[dict]:
    records = db.session.execute(
        db.select(DataSourceCoverage).order_by(DataSourceCoverage.source, DataSourceCoverage.refreshed_at.desc())
    ).scalars().all()
    latest_by_source: dict[str, DataSourceCoverage] = {}
    for record in records:
        latest_by_source.setdefault(record.source, record)
    due: list[dict] = []
    for source, record in latest_by_source.items():
        stale_after = _CADENCE_STALE_DAYS.get(record.cadence, 120)
        freshness = (today - record.latest_observation_date).days if record.latest_observation_date else None
        if record.status.value != "available":
            reason = record.warning or f"Source status is {record.status.value}."
        elif freshness is not None and freshness > stale_after:
            reason = f"Latest observation is {freshness} days old; expected cadence is {record.cadence}."
        else:
            continue
        due.append({"source": source, "record": record, "reason": reason})
    return due


def _rental_comparables_due(user: User, today: date) -> list[dict]:
    """Surface unsupported or weak comp evidence before it reaches underwriting.

    This follows the same active-listing boundary as the decision queue: terminal properties do
    not generate new follow-up work, and every item stays within the owning workspace.
    """
    listings = db.session.execute(
        db.select(Listing).where(Listing.user_id == user.id).order_by(Listing.updated_at.desc())
    ).scalars().all()
    due: list[dict] = []
    for listing in listings:
        latest = listing.decisions[0] if listing.decisions else None
        if latest and latest.status in _TERMINAL_LISTING_STATES:
            continue
        summary = summarize_rent_comps(
            listing, as_of=today, criteria=criteria_from_policy(user.rent_comp_policy)
        )
        reason = _rent_comp_review_reason(summary)
        if reason:
            due.append({"listing": listing, "summary": summary, "reason": reason})
    return due


def _rent_comp_review_reason(summary: RentCompSummary) -> str | None:
    if summary.suggested_monthly_rent is None:
        return summary.reason or "Add dated matching rental comparables before relying on a rent estimate."
    if summary.evidence_quality_score is None or summary.evidence_quality_score < 70:
        next_step = (
            "Add traceable source links."
            if summary.source_url_count == 0
            else "Verify another independent source or reduce reliance on manual adjustments."
        )
        return (
            f"Rental evidence is {summary.evidence_quality_label.lower()} "
            f"({summary.evidence_quality_score}/100). {next_step}"
        )
    return None


def _tasks_due(user: User, today: date) -> list[dict]:
    """Open action items due today or earlier, scoped to the owning workspace."""
    tasks = db.session.execute(
        db.select(ActionItem)
        .where(
            ActionItem.user_id == user.id,
            ActionItem.status == ActionItemStatus.OPEN,
            ActionItem.due_on <= today,
        )
        .order_by(ActionItem.due_on, ActionItem.created_at)
    ).scalars().all()
    return [
        {
            "action_item": item,
            "reason": "Due today" if item.due_on == today else f"Overdue since {item.due_on.isoformat()}",
        }
        for item in tasks
    ]

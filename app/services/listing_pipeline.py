"""Private, decision-record-based deal-flow preparation for an agent workspace."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Iterable

from app.models import ActionItemStatus, Listing, ListingDecisionStatus


@dataclass(frozen=True)
class PipelineCard:
    listing: Listing
    latest_decision: object | None
    next_action: object | None

    @property
    def decision_label(self) -> str:
        if self.latest_decision is None:
            return "No decision record"
        return self.latest_decision.status.value.replace("_", " ").capitalize()


@dataclass(frozen=True)
class PipelineColumn:
    key: str
    label: str
    description: str
    cards: tuple[PipelineCard, ...]


_PIPELINE_STAGES = (
    ("researching", "Researching", "No decision record or explicitly researching", {None, ListingDecisionStatus.RESEARCHING}),
    ("pursuing", "Pursuing", "Active diligence", {ListingDecisionStatus.PURSUING}),
    ("offered", "Offered", "Offer submitted", {ListingDecisionStatus.OFFERED}),
    ("under_contract", "Under contract", "Contract and closing work", {ListingDecisionStatus.UNDER_CONTRACT}),
    ("acquired", "Acquired", "Recorded acquisition", {ListingDecisionStatus.ACQUIRED}),
    ("passed", "Passed", "Documented pass", {ListingDecisionStatus.PASSED}),
    ("archived", "Archived", "Inactive research", {ListingDecisionStatus.ARCHIVED}),
)


def build_listing_pipeline(listings: Iterable[Listing]) -> tuple[PipelineColumn, ...]:
    """Group listings by latest immutable decision while retaining no-decision visibility."""
    grouped: dict[str, list[PipelineCard]] = {key: [] for key, _, _, _ in _PIPELINE_STAGES}
    for listing in listings:
        latest_decision = listing.decisions[0] if listing.decisions else None
        status = latest_decision.status if latest_decision else None
        stage = next(key for key, _, _, statuses in _PIPELINE_STAGES if status in statuses)
        grouped[stage].append(
            PipelineCard(
                listing=listing,
                latest_decision=latest_decision,
                next_action=_next_open_action(listing),
            )
        )
    return tuple(
        PipelineColumn(
            key=key,
            label=label,
            description=description,
            cards=tuple(sorted(grouped[key], key=_card_sort_key)),
        )
        for key, label, description, _ in _PIPELINE_STAGES
    )


def _next_open_action(listing: Listing):
    open_actions = [item for item in listing.action_items if item.status == ActionItemStatus.OPEN]
    return min(open_actions, key=lambda item: (item.due_on, item.created_at), default=None)


def _card_sort_key(card: PipelineCard):
    next_action = card.next_action
    created_at = card.listing.created_at or datetime.min
    return (
        next_action is None,
        next_action.due_on if next_action else created_at.date(),
        created_at,
    )

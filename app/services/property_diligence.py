"""Repeatable, private property-research follow-ups for agent workspaces."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Iterable

from app.models import ActionItem, ActionItemPriority, ActionItemStatus, Listing


@dataclass(frozen=True)
class DiligenceStep:
    """One intentionally generic, non-contact-enrichment research step."""

    key: str
    title: str
    description: str
    due_offset_days: int
    priority: ActionItemPriority


PROPERTY_DILIGENCE_STEPS: tuple[DiligenceStep, ...] = (
    DiligenceStep(
        "rent_evidence",
        "Verify rental comparable evidence",
        "Record recent, source-backed rent comps and resolve any eligibility or evidence-quality gaps.",
        0,
        ActionItemPriority.HIGH,
    ),
    DiligenceStep(
        "operating_costs",
        "Confirm operating costs",
        "Verify taxes, insurance, HOA, maintenance, utilities, management, and reserve assumptions before relying on cash flow.",
        1,
        ActionItemPriority.HIGH,
    ),
    DiligenceStep(
        "property_records",
        "Review property records and disclosures",
        "Review publicly available parcel facts and the supplied title, disclosure, permit, and condition documents.",
        2,
        ActionItemPriority.NORMAL,
    ),
    DiligenceStep(
        "finance",
        "Confirm financing assumptions",
        "Compare current lender terms, cash-to-close assumptions, and downside-rate sensitivity.",
        3,
        ActionItemPriority.NORMAL,
    ),
    DiligenceStep(
        "decision",
        "Document the property decision",
        "Capture the next step, unresolved risks, and evidence in an immutable decision record.",
        4,
        ActionItemPriority.HIGH,
    ),
)


@dataclass(frozen=True)
class DiligenceItem:
    step: DiligenceStep
    action_item: ActionItem | None
    state: str


@dataclass(frozen=True)
class DiligenceProgress:
    items: tuple[DiligenceItem, ...]

    @property
    def complete_count(self) -> int:
        return sum(item.state == "completed" for item in self.items)

    @property
    def total_count(self) -> int:
        return len(self.items)

    @property
    def has_created_items(self) -> bool:
        return any(item.action_item is not None for item in self.items)

    @property
    def is_complete(self) -> bool:
        return self.complete_count == self.total_count


def build_property_diligence(action_items: Iterable[ActionItem]) -> DiligenceProgress:
    """Map existing listing-owned follow-ups to the standard checklist without mutating them."""
    by_title = {item.title.casefold(): item for item in action_items}
    items: list[DiligenceItem] = []
    for step in PROPERTY_DILIGENCE_STEPS:
        action_item = by_title.get(step.title.casefold())
        state = _state_for(action_item)
        items.append(DiligenceItem(step=step, action_item=action_item, state=state))
    return DiligenceProgress(items=tuple(items))


def create_missing_property_diligence_items(
    listing: Listing, *, today: date
) -> list[ActionItem]:
    """Return only missing checklist tasks; callers explicitly add/commit the private records.

    Existing completed and canceled items are deliberately treated as intentional history.  A
    repeated click therefore cannot spam the task queue or revive a task the agent canceled.
    """
    existing_titles = {item.title.casefold() for item in listing.action_items}
    created: list[ActionItem] = []
    for step in PROPERTY_DILIGENCE_STEPS:
        if step.title.casefold() in existing_titles:
            continue
        created.append(
            ActionItem(
                user_id=listing.user_id,
                client_matter_id=listing.client_matter_id,
                listing_id=listing.id,
                title=step.title,
                notes=step.description,
                due_on=today + timedelta(days=step.due_offset_days),
                priority=step.priority,
                status=ActionItemStatus.OPEN,
            )
        )
    return created


def _state_for(action_item: ActionItem | None) -> str:
    if action_item is None:
        return "not_started"
    if action_item.status == ActionItemStatus.COMPLETED:
        return "completed"
    if action_item.status == ActionItemStatus.CANCELED:
        return "canceled"
    return "open"

"""Private action-item queue filtering and presentation helpers.

The browser route owns SQL access; this module keeps the user-visible filter rules pure so a
large private workflow cannot accidentally lose its owner scope while the UI evolves.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Iterable, Mapping

from app.models import ActionItem, ActionItemPriority, ActionItemStatus


STATUS_FILTERS = ("open", "completed", "canceled", "all")
PRIORITY_FILTERS = ("all", "high", "normal", "low")
DUE_FILTERS = ("all", "overdue", "today", "next_7_days", "later")


@dataclass(frozen=True)
class ActionItemFilters:
    """Validated, owner-scoped parameters for a private follow-up queue."""

    status: str = "open"
    priority: str = "all"
    due: str = "all"
    client_matter_id: int | None = None
    listing_id: int | None = None

    @property
    def has_context_filter(self) -> bool:
        return self.client_matter_id is not None or self.listing_id is not None


def parse_action_item_filters(
    args: Mapping[str, str],
    *,
    client_matter_ids: Iterable[int],
    listing_ids: Iterable[int],
) -> ActionItemFilters:
    """Return safe filter values; context IDs must belong to the signed-in user.

    Invalid query values fall back to the intentionally conservative default queue rather than
    becoming an error page or revealing whether another user's record ID exists.
    """

    status = args.get("status", "open")
    priority = args.get("priority", "all")
    due = args.get("due", "all")
    return ActionItemFilters(
        status=status if status in STATUS_FILTERS else "open",
        priority=priority if priority in PRIORITY_FILTERS else "all",
        due=due if due in DUE_FILTERS else "all",
        client_matter_id=_owned_optional_id(args.get("client_matter_id"), set(client_matter_ids)),
        listing_id=_owned_optional_id(args.get("listing_id"), set(listing_ids)),
    )


def filter_action_items(
    action_items: Iterable[ActionItem], filters: ActionItemFilters, *, today: date
) -> list[ActionItem]:
    """Apply queue filters after the caller has already constrained records by owner."""

    filtered = []
    for item in action_items:
        if filters.status != "all" and item.status.value != filters.status:
            continue
        if filters.priority != "all" and item.priority.value != filters.priority:
            continue
        if filters.client_matter_id is not None and item.client_matter_id != filters.client_matter_id:
            continue
        if filters.listing_id is not None and item.listing_id != filters.listing_id:
            continue
        if not _matches_due_window(item, filters.due, today=today):
            continue
        filtered.append(item)
    return filtered


def sort_open_action_items(action_items: Iterable[ActionItem]) -> list[ActionItem]:
    priority_order = {
        ActionItemPriority.HIGH.value: 0,
        ActionItemPriority.NORMAL.value: 1,
        ActionItemPriority.LOW.value: 2,
    }
    return sorted(action_items, key=lambda item: (item.due_on, priority_order[item.priority.value], item.created_at))


def sort_closed_action_items(action_items: Iterable[ActionItem]) -> list[ActionItem]:
    return sorted(action_items, key=lambda item: (item.updated_at, item.created_at), reverse=True)


def queue_summary(action_items: Iterable[ActionItem], *, today: date) -> dict[str, int]:
    """Counts keep triage visible even when the current view has a narrow filter."""

    items = list(action_items)
    open_items = [item for item in items if item.status == ActionItemStatus.OPEN]
    return {
        "open": len(open_items),
        "overdue": sum(item.due_on < today for item in open_items),
        "today": sum(item.due_on == today for item in open_items),
        "next_7_days": sum(today < item.due_on <= today.fromordinal(today.toordinal() + 7) for item in open_items),
    }


def _owned_optional_id(value: str | None, owner_ids: set[int]) -> int | None:
    try:
        parsed = int(value) if value else None
    except (TypeError, ValueError):
        return None
    return parsed if parsed in owner_ids else None


def _matches_due_window(item: ActionItem, due: str, *, today: date) -> bool:
    if due == "all":
        return True
    # Overdue/today/upcoming are active-work concepts, never retroactively applied to history.
    if item.status != ActionItemStatus.OPEN:
        return False
    if due == "overdue":
        return item.due_on < today
    if due == "today":
        return item.due_on == today
    week_end = today.fromordinal(today.toordinal() + 7)
    if due == "next_7_days":
        return today < item.due_on <= week_end
    if due == "later":
        return item.due_on > week_end
    return True

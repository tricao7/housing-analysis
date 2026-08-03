"""Standards-oriented iCalendar export for private action-item follow-ups."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Iterable

from app.models import ActionItem, ActionItemStatus


def action_items_to_icalendar(items: Iterable[ActionItem], *, generated_at: datetime | None = None) -> str:
    """Return an RFC 5545-style all-day calendar with only the supplied private items.

    Caller ownership scoping is intentionally outside this pure serializer. Dates are all-day
    because action items have no time-of-day field. Calendar consumers expect DTEND to be
    exclusive, so every one-day task ends on the following date.
    """
    generated_at = generated_at or datetime.now(timezone.utc)
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Housing Intelligence Workspace//Private Action Items//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
    ]
    for item in items:
        lines.extend(_event_lines(item, generated_at))
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold_ical_line(line) for line in lines) + "\r\n"


def _event_lines(item: ActionItem, generated_at: datetime) -> list[str]:
    context = []
    if item.client_matter:
        context.append(f"Client matter: {item.client_matter.display_name}")
    if item.listing:
        context.append(f"Listing: {item.listing.full_address}")
    if item.notes:
        context.append(item.notes)
    return [
        "BEGIN:VEVENT",
        f"UID:action-item-{item.id}@housing-intelligence.local",
        f"DTSTAMP:{_timestamp(generated_at)}",
        f"DTSTART;VALUE=DATE:{_date(item.due_on)}",
        f"DTEND;VALUE=DATE:{_date(item.due_on + timedelta(days=1))}",
        f"SUMMARY:{_escape(item.title)}",
        f"DESCRIPTION:{_escape(chr(10).join(context))}" if context else "DESCRIPTION:",
        f"PRIORITY:{_priority(item.priority.value)}",
        f"STATUS:{_status(item.status)}",
        "END:VEVENT",
    ]


def _timestamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _date(value: date) -> str:
    return value.strftime("%Y%m%d")


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\\n").replace("\n", "\\n")


def _priority(value: str) -> int:
    return {"high": 1, "normal": 5, "low": 9}.get(value, 5)


def _status(value: ActionItemStatus) -> str:
    return {
        ActionItemStatus.OPEN: "CONFIRMED",
        ActionItemStatus.COMPLETED: "COMPLETED",
        ActionItemStatus.CANCELED: "CANCELLED",
    }[value]


def _fold_ical_line(line: str) -> str:
    """Fold long content lines at 75 octets without splitting a Unicode code point."""
    chunks: list[str] = []
    current = ""
    current_size = 0
    limit = 75
    for character in line:
        character_size = len(character.encode("utf-8"))
        if current and current_size + character_size > limit:
            chunks.append(current)
            current = " " + character
            current_size = 1 + character_size
            limit = 75
        else:
            current += character
            current_size += character_size
    chunks.append(current)
    return "\r\n".join(chunks)

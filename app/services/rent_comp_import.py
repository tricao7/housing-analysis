"""Safe, reproducible CSV intake for private rental-comparable evidence."""

from __future__ import annotations

import csv
import hashlib
import io
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import BinaryIO
from urllib.parse import urlparse

from app.models import Listing, RentalComparable


REQUIRED_COLUMNS = {
    "address_label",
    "city",
    "state",
    "property_type",
    "bedrooms",
    "square_feet",
    "monthly_rent",
    "observed_on",
}
OPTIONAL_COLUMNS = {
    "postal_code",
    "bathrooms",
    "source_label",
    "source_url",
    "notes",
    "monthly_adjustment",
    "adjustment_notes",
}
ALL_COLUMNS = REQUIRED_COLUMNS | OPTIONAL_COLUMNS
MAX_FILE_BYTES = 2 * 1024 * 1024
RENT_COMP_CSV_TEMPLATE = """address_label,city,state,postal_code,property_type,bedrooms,bathrooms,square_feet,monthly_rent,monthly_adjustment,adjustment_notes,observed_on,source_label,source_url,notes
123 Example Street,San Diego,CA,92101,Single Family,3,2,1500,4200,0,,2026-08-01,MLS export,https://example.com/comp,\"Parking included; no concessions observed\"
"""


@dataclass(frozen=True)
class ParsedRentalComparable:
    values: dict[str, object]
    fingerprint: str
    row_number: int


@dataclass(frozen=True)
class RentalCompImportResult:
    rows: tuple[ParsedRentalComparable, ...]
    errors: tuple[str, ...]
    headers: tuple[str, ...]

    @property
    def valid(self) -> bool:
        return bool(self.rows) and not self.errors


def parse_rental_comp_csv(
    stream: BinaryIO,
    *,
    default_source_label: str,
    max_rows: int = 1000,
) -> RentalCompImportResult:
    """Parse one agent-provided CSV without persisting any partial rows.

    The caller must save rows transactionally only when ``result.valid``. Input is kept small,
    accepts UTF-8/BOM CSVs, and rejects malformed, undated, or unsafe source links.
    """
    raw = stream.read(MAX_FILE_BYTES + 1)
    if len(raw) > MAX_FILE_BYTES:
        return RentalCompImportResult((), ("CSV exceeds the 2 MB import limit.",), ())
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return RentalCompImportResult((), ("CSV must be UTF-8 encoded.",), ())

    reader = csv.DictReader(io.StringIO(text))
    headers = tuple((header or "").strip() for header in (reader.fieldnames or ()))
    missing_headers = sorted(REQUIRED_COLUMNS - set(headers))
    unknown_headers = sorted(set(headers) - ALL_COLUMNS)
    if missing_headers:
        return RentalCompImportResult(
            (),
            ("Missing required columns: " + ", ".join(missing_headers) + ".",),
            headers,
        )
    if unknown_headers:
        return RentalCompImportResult(
            (),
            ("Unsupported columns: " + ", ".join(unknown_headers) + ".",),
            headers,
        )

    rows: list[ParsedRentalComparable] = []
    errors: list[str] = []
    fingerprints: set[str] = set()
    for row_number, raw_row in enumerate(reader, start=2):
        if row_number - 1 > max_rows:
            errors.append(f"CSV exceeds the {max_rows}-row import limit.")
            break
        if not any((value or "").strip() for value in raw_row.values()):
            continue
        try:
            values = _parse_row(raw_row, default_source_label=default_source_label)
        except ValueError as error:
            errors.append(f"Row {row_number}: {error}")
            continue
        fingerprint = _fingerprint(values)
        if fingerprint in fingerprints:
            errors.append(f"Row {row_number}: duplicate of another row in this CSV.")
            continue
        fingerprints.add(fingerprint)
        rows.append(ParsedRentalComparable(values=values, fingerprint=fingerprint, row_number=row_number))

    if not rows and not errors:
        errors.append("CSV contains no comparable rows.")
    return RentalCompImportResult(tuple(rows), tuple(errors), headers)


def insert_rental_comp_rows(
    listing: Listing,
    user_id: int,
    result: RentalCompImportResult,
    *,
    existing_fingerprints: set[str],
) -> tuple[list[RentalComparable], int]:
    """Build only unseen records for a valid parsed file; caller owns the transaction."""
    if not result.valid:
        raise ValueError("Only a valid rental-comparable CSV may be imported.")
    added: list[RentalComparable] = []
    skipped = 0
    for row in result.rows:
        if row.fingerprint in existing_fingerprints:
            skipped += 1
            continue
        added.append(
            RentalComparable(
                listing_id=listing.id,
                user_id=user_id,
                import_fingerprint=row.fingerprint,
                **row.values,
            )
        )
    return added, skipped


def _parse_row(raw: dict[str | None, str | None], *, default_source_label: str) -> dict[str, object]:
    if None in raw:
        raise ValueError("contains more cells than the CSV header")
    row = {(key or "").strip(): (value or "").strip() for key, value in raw.items()}
    required_text = ("address_label", "city", "state", "property_type", "observed_on")
    for column in required_text:
        if not row.get(column):
            raise ValueError(f"{column} is required")
    state = row["state"].upper()
    if len(state) != 2 or not state.isalpha():
        raise ValueError("state must be a two-letter abbreviation")
    source_label = row.get("source_label") or default_source_label.strip()
    if not source_label:
        raise ValueError("source_label is required")
    source_url = row.get("source_url") or None
    if source_url:
        parsed = urlparse(source_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("source_url must use http:// or https://")
    monthly_rent = _decimal(row.get("monthly_rent"), "monthly_rent", minimum=Decimal("0"))
    monthly_adjustment = _decimal_or_none(
        row.get("monthly_adjustment"), "monthly_adjustment", minimum=Decimal("-100000")
    ) or Decimal("0")
    if monthly_adjustment > Decimal("100000"):
        raise ValueError("monthly_adjustment must be no more than 100000")
    if monthly_rent + monthly_adjustment <= 0:
        raise ValueError("monthly_rent plus monthly_adjustment must remain above 0")
    adjustment_notes = row.get("adjustment_notes") or None
    if adjustment_notes and len(adjustment_notes) > 5000:
        raise ValueError("adjustment_notes must be 5000 characters or fewer")
    if monthly_adjustment and not adjustment_notes:
        raise ValueError("adjustment_notes is required for a non-zero monthly_adjustment")
    return {
        "address_label": row["address_label"],
        "city": row["city"],
        "state": state,
        "postal_code": row.get("postal_code") or None,
        "property_type": row["property_type"],
        "bedrooms": _int(row.get("bedrooms"), "bedrooms", minimum=0),
        "bathrooms": _decimal_or_none(row.get("bathrooms"), "bathrooms", minimum=Decimal("0")),
        "square_feet": _int(row.get("square_feet"), "square_feet", minimum=1),
        "monthly_rent": monthly_rent,
        "monthly_adjustment": monthly_adjustment,
        "adjustment_notes": adjustment_notes,
        "observed_on": _date(row["observed_on"]),
        "source_label": source_label,
        "source_url": source_url,
        "notes": row.get("notes") or None,
    }


def _int(raw: str | None, column: str, *, minimum: int) -> int:
    try:
        value = int(raw or "")
    except ValueError as error:
        raise ValueError(f"{column} must be a whole number") from error
    if value < minimum:
        raise ValueError(f"{column} must be at least {minimum}")
    return value


def _decimal(raw: str | None, column: str, *, minimum: Decimal) -> Decimal:
    try:
        value = Decimal(raw or "")
    except InvalidOperation as error:
        raise ValueError(f"{column} must be numeric") from error
    if value < minimum:
        raise ValueError(f"{column} must be at least {minimum}")
    return value


def _decimal_or_none(raw: str | None, column: str, *, minimum: Decimal) -> Decimal | None:
    return None if not raw else _decimal(raw, column, minimum=minimum)


def _date(raw: str) -> date:
    for pattern in ("%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(raw, pattern).date()
        except ValueError:
            continue
    raise ValueError("observed_on must use YYYY-MM-DD or MM/DD/YYYY")


def _fingerprint(values: dict[str, object]) -> str:
    canonical = "|".join(f"{key}={values[key]}" for key in sorted(values))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

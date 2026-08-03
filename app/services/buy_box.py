"""Deterministic fit checks that compare a candidate listing with a user's buy box."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from app.models import BuyBox, Listing
from app.services.rental_underwriting import RentalUnderwriting, StressTestResult, stress_test, underwrite


class FitStatus(str, Enum):
    STRONG_FIT = "strong_fit"
    NEEDS_REVIEW = "needs_review"
    DOES_NOT_FIT = "does_not_fit"


@dataclass(frozen=True)
class BuyBoxFit:
    buy_box: BuyBox
    status: FitStatus
    score: int | None
    checks: list[dict]
    monthly_cash_flow: float | None
    underwriting: RentalUnderwriting | None
    stress_tests: list[StressTestResult]


def evaluate_listing(listing: Listing, buy_box: BuyBox) -> BuyBoxFit:
    """Compare one listing against configured criteria without guessing at missing inputs."""
    checks: list[dict] = []
    _location_checks(listing, buy_box, checks)
    _range_check(checks, "Purchase price", _number(listing.list_price), _number(buy_box.min_price), _number(buy_box.max_price), "$", "price")
    _minimum_check(checks, "Bedrooms", listing.bedrooms, buy_box.min_bedrooms, "beds")
    _minimum_check(checks, "Bathrooms", _number(listing.bathrooms), buy_box.min_bathrooms, "baths")
    _minimum_check(checks, "Square feet", listing.square_feet, buy_box.min_square_feet, "sq ft")
    _minimum_check(checks, "Year built", listing.year_built, buy_box.min_year_built, "")
    _property_type_check(listing, buy_box, checks)
    underwriting = _cash_flow_check(listing, buy_box, checks)
    stress_tests, _ = stress_test(listing, buy_box) if underwriting else ([], [])

    evaluated = [check for check in checks if check["outcome"] in {"pass", "fail"}]
    missing = any(check["outcome"] == "missing" for check in checks)
    failed = any(check["outcome"] == "fail" for check in checks)
    score = round(sum(check["outcome"] == "pass" for check in evaluated) / len(evaluated) * 100) if evaluated else None
    if failed:
        status = FitStatus.DOES_NOT_FIT
    elif not evaluated or missing:
        status = FitStatus.NEEDS_REVIEW
    else:
        status = FitStatus.STRONG_FIT
    return BuyBoxFit(
        buy_box,
        status,
        score,
        checks,
        underwriting.monthly_cash_flow if underwriting else None,
        underwriting,
        stress_tests,
    )


def _location_checks(listing: Listing, buy_box: BuyBox, checks: list[dict]) -> None:
    if buy_box.target_state:
        _exact_check(checks, "Target state", listing.state, buy_box.target_state, "state")
    if buy_box.target_city:
        _exact_check(checks, "Target city", listing.city, buy_box.target_city, "city")


def _property_type_check(listing: Listing, buy_box: BuyBox, checks: list[dict]) -> None:
    if not buy_box.property_types:
        return
    if not listing.property_type:
        checks.append(_missing("Property type", "Enter the listing's property type."))
        return
    accepted = {value.casefold() for value in buy_box.property_types}
    actual = listing.property_type.casefold()
    checks.append(_result("Property type", "pass" if actual in accepted else "fail", listing.property_type, ", ".join(buy_box.property_types)))


def _range_check(checks: list[dict], label: str, value: float | None, minimum: float | None, maximum: float | None, prefix: str, unit: str) -> None:
    if minimum is None and maximum is None:
        return
    if value is None:
        checks.append(_missing(label, f"Enter {label.lower()} to evaluate this criterion."))
        return
    passed = (minimum is None or value >= minimum) and (maximum is None or value <= maximum)
    target = " to ".join(
        part for part in (f"{prefix}{minimum:,.0f}" if minimum is not None else None, f"{prefix}{maximum:,.0f}" if maximum is not None else None) if part
    )
    checks.append(_result(label, "pass" if passed else "fail", f"{prefix}{value:,.0f} {unit}".strip(), target))


def _minimum_check(checks: list[dict], label: str, value, minimum, unit: str) -> None:
    if minimum is None:
        return
    if value is None:
        checks.append(_missing(label, f"Enter {label.lower()} to evaluate this criterion."))
        return
    checks.append(_result(label, "pass" if value >= minimum else "fail", f"{value:g} {unit}".strip(), f"≥ {minimum:g} {unit}".strip()))


def _exact_check(checks: list[dict], label: str, value: str | None, expected: str, unit: str) -> None:
    if not value:
        checks.append(_missing(label, f"Enter the listing {unit} to evaluate this criterion."))
        return
    checks.append(_result(label, "pass" if value.casefold() == expected.casefold() else "fail", value, expected))


def _cash_flow_check(listing: Listing, buy_box: BuyBox, checks: list[dict]) -> RentalUnderwriting | None:
    underwriting, missing = underwrite(listing, buy_box)
    if buy_box.min_monthly_cash_flow is None:
        return underwriting
    if missing:
        checks.append(_missing("Projected monthly cash flow", f"Enter {', '.join(missing)}; zero must be entered explicitly when applicable."))
        return None
    assert underwriting is not None
    cash_flow = underwriting.monthly_cash_flow
    threshold = _number(buy_box.min_monthly_cash_flow) or 0
    checks.append(_result("Projected monthly cash flow", "pass" if cash_flow >= threshold else "fail", f"${cash_flow:,.0f}", f"≥ ${threshold:,.0f}"))
    return underwriting


def _result(label: str, outcome: str, actual: str, target: str) -> dict:
    return {"label": label, "outcome": outcome, "actual": actual, "target": target}


def _missing(label: str, detail: str) -> dict:
    return {"label": label, "outcome": "missing", "actual": "—", "target": detail}


def _number(value) -> float | None:
    return float(Decimal(value)) if value is not None else None

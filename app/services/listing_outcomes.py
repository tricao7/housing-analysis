"""Conservative comparisons between a private property decision and later outcome evidence."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from app.models import Listing


@dataclass(frozen=True)
class ListingOutcomeSummary:
    actual_sale_price: Decimal | None
    actual_sold_on: date | None
    sale_price_delta: Decimal | None
    sale_price_delta_pct: Decimal | None
    achieved_monthly_rent: Decimal | None
    achieved_rent_observed_on: date | None
    decision_monthly_rent: Decimal | None
    decision_rent_label: str | None
    achieved_rent_delta: Decimal | None
    achieved_rent_delta_pct: Decimal | None
    forecast_expected_price: Decimal | None
    forecast_sale_delta: Decimal | None
    outcome_notes: str | None

    @property
    def has_recorded_outcome(self) -> bool:
        return self.actual_sale_price is not None or self.achieved_monthly_rent is not None or bool(self.outcome_notes)


def summarize_listing_outcome(listing: Listing) -> ListingOutcomeSummary:
    """Compare only known values; unavailable evidence is not treated as a successful outcome."""
    sale_price = _decimal_or_none(listing.actual_sale_price)
    list_price = _decimal_or_none(listing.list_price)
    decision_rent, decision_label = _latest_decision_rent(listing)
    achieved_rent = _decimal_or_none(listing.achieved_monthly_rent)
    latest_forecast = listing.forecasts[0] if listing.forecasts else None
    expected_price = _decimal_or_none(latest_forecast.expected_market_price) if latest_forecast else None
    return ListingOutcomeSummary(
        actual_sale_price=sale_price,
        actual_sold_on=listing.actual_sold_on,
        sale_price_delta=_difference(sale_price, list_price),
        sale_price_delta_pct=_percentage_difference(sale_price, list_price),
        achieved_monthly_rent=achieved_rent,
        achieved_rent_observed_on=listing.achieved_rent_observed_on,
        decision_monthly_rent=decision_rent,
        decision_rent_label=decision_label,
        achieved_rent_delta=_difference(achieved_rent, decision_rent),
        achieved_rent_delta_pct=_percentage_difference(achieved_rent, decision_rent),
        forecast_expected_price=expected_price,
        forecast_sale_delta=_difference(sale_price, expected_price),
        outcome_notes=listing.outcome_notes,
    )


def _latest_decision_rent(listing: Listing) -> tuple[Decimal | None, str | None]:
    for decision in listing.decisions:
        value = _decimal_or_none(decision.underwriting_snapshot.get("estimated_monthly_rent"))
        if value is not None:
            return value, f"Immutable decision from {decision.created_at.date().isoformat()}"
    return None, None


def _difference(actual: Decimal | None, baseline: Decimal | None) -> Decimal | None:
    if actual is None or baseline is None:
        return None
    return (actual - baseline).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _percentage_difference(actual: Decimal | None, baseline: Decimal | None) -> Decimal | None:
    if actual is None or baseline is None or baseline == 0:
        return None
    return ((actual - baseline) / baseline * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _decimal_or_none(value) -> Decimal | None:
    return Decimal(str(value)) if value is not None else None

"""Prepared, consistent side-by-side facts for private listing comparisons."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Iterable

from app.models import BuyBox, Listing
from app.services.buy_box import BuyBoxFit, evaluate_listing
from app.services.listing_outcomes import ListingOutcomeSummary, summarize_listing_outcome
from app.services.rent_comps import RentCompCriteria, RentCompSummary, summarize_rent_comps


@dataclass(frozen=True)
class ListingComparison:
    """One candidate's prepared evidence; no unentered value is fabricated."""

    listing: Listing
    latest_decision: object | None
    price_per_square_foot: Decimal | None
    rent_comps: RentCompSummary
    buy_box_fit: BuyBoxFit | None
    outcome: ListingOutcomeSummary


def build_listing_comparisons(
    listings: Iterable[Listing], *, buy_box: BuyBox | None = None, rent_comp_criteria: RentCompCriteria | None = None
) -> list[ListingComparison]:
    """Apply identical buy-box and comp-matching standards to each candidate in order."""
    return [
        ListingComparison(
            listing=listing,
            latest_decision=listing.decisions[0] if listing.decisions else None,
            price_per_square_foot=_price_per_square_foot(listing),
            rent_comps=summarize_rent_comps(listing, criteria=rent_comp_criteria),
            buy_box_fit=evaluate_listing(listing, buy_box) if buy_box else None,
            outcome=summarize_listing_outcome(listing),
        )
        for listing in listings
    ]


def _price_per_square_foot(listing: Listing) -> Decimal | None:
    if listing.square_feet is None or listing.square_feet <= 0 or listing.list_price is None:
        return None
    return (Decimal(listing.list_price) / Decimal(listing.square_feet)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )

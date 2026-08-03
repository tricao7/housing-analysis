"""Immutable snapshots for private property-shortlist comparisons."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from app.models import BuyBox
from app.services.listing_comparison import ListingComparison
from app.services.rent_comps import EVIDENCE_QUALITY_VERSION, RENT_COMP_MATCHING_VERSION, assessment_snapshot


def build_comparison_snapshot(comparisons: list[ListingComparison], buy_box: BuyBox | None) -> dict:
    """Capture displayed comparison evidence without retaining live ORM references."""
    return {
        "version": "listing-comparison-v1",
        "captured_at": datetime.utcnow().isoformat(),
        "buy_box": _buy_box_snapshot(buy_box),
        "listings": [_listing_snapshot(comparison) for comparison in comparisons],
    }


def _buy_box_snapshot(buy_box: BuyBox | None) -> dict:
    if buy_box is None:
        return {"selected": False, "reason": "No shared buy box was selected."}
    return {
        "selected": True,
        "name": buy_box.name,
        "criteria": {
            "target_state": buy_box.target_state,
            "target_city": buy_box.target_city,
            "property_types": buy_box.property_types,
            "min_price": _number(buy_box.min_price),
            "max_price": _number(buy_box.max_price),
            "min_bedrooms": buy_box.min_bedrooms,
            "min_bathrooms": _number(buy_box.min_bathrooms),
            "min_square_feet": buy_box.min_square_feet,
            "min_year_built": buy_box.min_year_built,
            "down_payment_pct": _number(buy_box.down_payment_pct),
            "interest_rate_pct": _number(buy_box.interest_rate_pct),
            "loan_term_years": buy_box.loan_term_years,
            "vacancy_rate_pct": _number(buy_box.vacancy_rate_pct),
            "min_monthly_cash_flow": _number(buy_box.min_monthly_cash_flow),
        },
    }


def _listing_snapshot(comparison: ListingComparison) -> dict:
    listing = comparison.listing
    rent_comps = comparison.rent_comps
    assessments_by_id = {assessment.comparable_id: assessment for assessment in rent_comps.assessments}
    fit = comparison.buy_box_fit
    return {
        "listing_id": listing.id,
        "address": listing.full_address,
        "client_matter_label": listing.client_matter.display_name if listing.client_matter else None,
        "list_price": _number(listing.list_price),
        "listed_on": listing.listed_on.isoformat() if listing.listed_on else None,
        "city": listing.city,
        "state": listing.state,
        "postal_code": listing.postal_code,
        "property_type": listing.property_type,
        "bedrooms": listing.bedrooms,
        "bathrooms": _number(listing.bathrooms),
        "square_feet": listing.square_feet,
        "price_per_square_foot": _number(comparison.price_per_square_foot),
        "latest_decision": {
            "status": comparison.latest_decision.status.value,
            "created_at": comparison.latest_decision.created_at.isoformat(),
        }
        if comparison.latest_decision
        else None,
        "rent_evidence": {
            "matching_version": RENT_COMP_MATCHING_VERSION,
            "criteria": rent_comps.criteria.snapshot(),
            "evidence_quality_version": EVIDENCE_QUALITY_VERSION,
            "total_count": rent_comps.total_count,
            "fresh_count": rent_comps.fresh_count,
            "matched_count": rent_comps.matched_count,
            "suggested_monthly_rent": _number(rent_comps.suggested_monthly_rent),
            "median_observed_monthly_rent": _number(rent_comps.median_monthly_rent),
            "median_adjusted_monthly_rent": _number(rent_comps.median_adjusted_monthly_rent),
            "adjusted_count": rent_comps.adjusted_count,
            "evidence_quality_score": rent_comps.evidence_quality_score,
            "evidence_quality_label": rent_comps.evidence_quality_label,
            "source_url_count": rent_comps.source_url_count,
            "distinct_source_count": rent_comps.distinct_source_count,
            "median_observation_age_days": rent_comps.median_observation_age_days,
            "reason": rent_comps.reason,
            "matching_ids": list(rent_comps.matching_ids),
            "records": [
                {
                    "id": comp.id,
                    "address_label": comp.address_label,
                    "observed_monthly_rent": _number(comp.monthly_rent),
                    "monthly_adjustment": _number(comp.monthly_adjustment),
                    "adjusted_monthly_rent": _number(comp.adjusted_monthly_rent),
                    "adjustment_notes": comp.adjustment_notes,
                    "observed_on": comp.observed_on.isoformat(),
                    "source_label": comp.source_label,
                    "source_url": comp.source_url,
                    "matched": comp.id in rent_comps.matching_ids,
                    "eligibility": assessment_snapshot(assessments_by_id.get(comp.id)),
                }
                for comp in listing.rental_comparables
            ],
        },
        "buy_box_fit": _fit_snapshot(fit),
        "outcome": {
            "actual_sale_price": _number(comparison.outcome.actual_sale_price),
            "actual_sold_on": comparison.outcome.actual_sold_on.isoformat() if comparison.outcome.actual_sold_on else None,
            "achieved_monthly_rent": _number(comparison.outcome.achieved_monthly_rent),
            "achieved_rent_observed_on": comparison.outcome.achieved_rent_observed_on.isoformat() if comparison.outcome.achieved_rent_observed_on else None,
        },
    }


def _fit_snapshot(fit) -> dict | None:
    if fit is None:
        return None
    underwriting = fit.underwriting
    return {
        "status": fit.status.value,
        "score": fit.score,
        "monthly_cash_flow": _number(fit.monthly_cash_flow),
        "checks": fit.checks,
        "underwriting": {
            "cap_rate_pct": _number(underwriting.cap_rate_pct),
            "dscr": _number(underwriting.dscr),
            "monthly_cash_flow": _number(underwriting.monthly_cash_flow),
        }
        if underwriting
        else None,
    }


def _number(value):
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    return value

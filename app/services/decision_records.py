"""Create immutable, auditable property-decision records from current private evidence."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.models import BuyBox, Listing, ListingDecision, ListingDecisionStatus, User
from app.services.buy_box import evaluate_listing
from app.services.rent_comps import (
    EVIDENCE_QUALITY_VERSION,
    RENT_COMP_MATCHING_VERSION,
    assessment_snapshot,
    criteria_from_policy,
    summarize_rent_comps,
)


def create_decision(
    *,
    user: User,
    listing: Listing,
    status: ListingDecisionStatus,
    notes: str | None,
    buy_box: BuyBox | None,
) -> ListingDecision:
    """Store a point-in-time record; later edits cannot rewrite past decision evidence."""
    if listing.user_id != user.id:
        raise ValueError("A decision can only be recorded for a listing in your workspace.")
    if buy_box is not None and buy_box.user_id != user.id:
        raise ValueError("Select a buy box from your workspace.")
    return ListingDecision(
        listing_id=listing.id,
        user_id=user.id,
        status=status,
        notes=notes.strip() if notes else None,
        buy_box_snapshot=_buy_box_snapshot(listing, buy_box),
        underwriting_snapshot=_underwriting_snapshot(listing, user),
    )


def _buy_box_snapshot(listing: Listing, buy_box: BuyBox | None) -> dict:
    if buy_box is None:
        return {"selected": False, "reason": "No buy box selected for this decision."}
    fit = evaluate_listing(listing, buy_box)
    return {
        "selected": True,
        "name": buy_box.name,
        "criteria": {
            "target_state": buy_box.target_state,
            "target_city": buy_box.target_city,
            "property_types": buy_box.property_types,
            "min_price": _json_number(buy_box.min_price),
            "max_price": _json_number(buy_box.max_price),
            "min_bedrooms": buy_box.min_bedrooms,
            "min_bathrooms": buy_box.min_bathrooms,
            "min_square_feet": buy_box.min_square_feet,
            "min_year_built": buy_box.min_year_built,
            "down_payment_pct": buy_box.down_payment_pct,
            "interest_rate_pct": buy_box.interest_rate_pct,
            "loan_term_years": buy_box.loan_term_years,
            "vacancy_rate_pct": buy_box.vacancy_rate_pct,
            "min_monthly_cash_flow": _json_number(buy_box.min_monthly_cash_flow),
        },
        "fit": {
            "status": fit.status.value,
            "score": fit.score,
            "monthly_cash_flow": fit.monthly_cash_flow,
            "checks": fit.checks,
            "underwriting": _underwriting_metrics(fit.underwriting),
            "stress_tests": [_stress_test_metrics(test) for test in fit.stress_tests],
        },
    }


def _underwriting_snapshot(listing: Listing, user: User) -> dict:
    """Serialize only the property data currently shown in the user's private workspace."""
    rent_comps = summarize_rent_comps(listing, criteria=criteria_from_policy(user.rent_comp_policy))
    assessments_by_id = {assessment.comparable_id: assessment for assessment in rent_comps.assessments}
    return {
        "address": listing.full_address,
        "list_price": _json_number(listing.list_price),
        "listed_on": listing.listed_on.isoformat() if listing.listed_on else None,
        "property_type": listing.property_type,
        "bedrooms": listing.bedrooms,
        "bathrooms": _json_number(listing.bathrooms),
        "square_feet": listing.square_feet,
        "year_built": listing.year_built,
        "estimated_monthly_rent": _json_number(listing.estimated_monthly_rent),
        "annual_property_tax": _json_number(listing.annual_property_tax),
        "annual_insurance": _json_number(listing.annual_insurance),
        "monthly_hoa": _json_number(listing.monthly_hoa),
        "monthly_property_management": _json_number(listing.monthly_property_management),
        "monthly_utilities": _json_number(listing.monthly_utilities),
        "monthly_maintenance": _json_number(listing.monthly_maintenance),
        "monthly_capital_reserve": _json_number(listing.monthly_capital_reserve),
        "monthly_turnover_reserve": _json_number(listing.monthly_turnover_reserve),
        "rental_comparables": {
            "as_of_date": date.today().isoformat(),
            "matching_version": RENT_COMP_MATCHING_VERSION,
            "criteria": rent_comps.criteria.snapshot(),
            "evidence_quality_version": EVIDENCE_QUALITY_VERSION,
            "minimum_matching_comps": rent_comps.criteria.min_matching_comps,
            "matched_count": rent_comps.matched_count,
            "suggested_monthly_rent": _json_number(rent_comps.suggested_monthly_rent),
            "median_observed_monthly_rent": _json_number(rent_comps.median_monthly_rent),
            "median_adjusted_monthly_rent": _json_number(rent_comps.median_adjusted_monthly_rent),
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
                    "city": comp.city,
                    "state": comp.state,
                    "postal_code": comp.postal_code,
                    "property_type": comp.property_type,
                    "bedrooms": comp.bedrooms,
                    "bathrooms": _json_number(comp.bathrooms),
                    "square_feet": comp.square_feet,
                    "observed_monthly_rent": _json_number(comp.monthly_rent),
                    "monthly_adjustment": _json_number(comp.monthly_adjustment),
                    "adjusted_monthly_rent": _json_number(comp.adjusted_monthly_rent),
                    "adjustment_notes": comp.adjustment_notes,
                    "observed_on": comp.observed_on.isoformat(),
                    "source_label": comp.source_label,
                    "source_url": comp.source_url,
                    "notes": comp.notes,
                    "matched": comp.id in rent_comps.matching_ids,
                    "eligibility": assessment_snapshot(assessments_by_id.get(comp.id)),
                }
                for comp in listing.rental_comparables
            ],
        },
        "loan_scenarios": [
            {
                "label": scenario.label,
                "lender": scenario.lender.name if scenario.lender else None,
                "down_payment": _json_number(scenario.down_payment),
                "term_years": scenario.loan_term_years,
                "interest_rate_pct": scenario.interest_rate_pct,
                "points": scenario.points,
                "lender_fees": _json_number(scenario.lender_fees),
                "pmi_rate_pct": scenario.pmi_rate_pct,
            }
            for scenario in listing.loan_scenarios
        ],
    }


def _json_number(value) -> float | int | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    return value


def _underwriting_metrics(result) -> dict | None:
    if result is None:
        return None
    return {
        "gross_scheduled_rent_annual": result.gross_scheduled_rent_annual,
        "vacancy_loss_annual": result.vacancy_loss_annual,
        "effective_gross_income_annual": result.effective_gross_income_annual,
        "property_tax_annual": result.property_tax_annual,
        "insurance_annual": result.insurance_annual,
        "hoa_annual": result.hoa_annual,
        "property_management_annual": result.property_management_annual,
        "utilities_annual": result.utilities_annual,
        "repairs_and_maintenance_annual": result.repairs_and_maintenance_annual,
        "capital_reserve_annual": result.capital_reserve_annual,
        "turnover_reserve_annual": result.turnover_reserve_annual,
        "operating_expenses_annual": result.operating_expenses_annual,
        "net_operating_income_annual": result.net_operating_income_annual,
        "cap_rate_pct": result.cap_rate_pct,
        "annual_debt_service": result.annual_debt_service,
        "dscr": result.dscr,
        "annual_cash_flow": result.annual_cash_flow,
        "monthly_cash_flow": result.monthly_cash_flow,
        "cash_invested": result.cash_invested,
        "cash_on_cash_return_pct": result.cash_on_cash_return_pct,
    }


def _stress_test_metrics(test) -> dict:
    return {
        "name": test.name,
        "description": test.description,
        "rent_change_pct": test.rent_change_pct,
        "vacancy_rate_pct": test.vacancy_rate_pct,
        "expense_change_pct": test.expense_change_pct,
        "interest_rate_pct": test.interest_rate_pct,
        "underwriting": _underwriting_metrics(test.underwriting),
    }

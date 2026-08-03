"""Safe, portable export of a user's private workspace data."""

from __future__ import annotations

import enum
from datetime import date, datetime
from decimal import Decimal

from app.extensions import db
from app.models import (
    ActionItem,
    AreaBrief,
    BuyBox,
    ClientMatter,
    Lender,
    Listing,
    ListingComparisonRecord,
    RentCompPolicy,
    SavedArea,
    User,
)


def export_workspace(user: User) -> dict:
    """Return only user-owned research data; credentials and other users are never serialized."""
    saved_areas = db.session.execute(
        db.select(SavedArea).where(SavedArea.user_id == user.id).order_by(SavedArea.created_at)
    ).scalars().all()
    buy_boxes = db.session.execute(
        db.select(BuyBox).where(BuyBox.user_id == user.id).order_by(BuyBox.created_at)
    ).scalars().all()
    client_matters = db.session.execute(
        db.select(ClientMatter)
        .where(ClientMatter.user_id == user.id)
        .order_by(ClientMatter.created_at)
    ).scalars().all()
    action_items = db.session.execute(
        db.select(ActionItem).where(ActionItem.user_id == user.id).order_by(ActionItem.created_at)
    ).scalars().all()
    listings = db.session.execute(
        db.select(Listing).where(Listing.user_id == user.id).order_by(Listing.created_at)
    ).scalars().all()
    lenders = db.session.execute(
        db.select(Lender).where(Lender.user_id == user.id).order_by(Lender.name)
    ).scalars().all()
    briefs = db.session.execute(
        db.select(AreaBrief).where(AreaBrief.user_id == user.id).order_by(AreaBrief.created_at)
    ).scalars().all()
    comparisons = db.session.execute(
        db.select(ListingComparisonRecord)
        .where(ListingComparisonRecord.user_id == user.id)
        .order_by(ListingComparisonRecord.created_at)
    ).scalars().all()
    rent_comp_policy = db.session.scalar(db.select(RentCompPolicy).where(RentCompPolicy.user_id == user.id))
    return {
        "schema_version": "workspace-export-v2",
        "exported_at": datetime.utcnow(),
        "user": {"email": user.email, "display_name": user.display_name, "created_at": user.created_at},
        "saved_areas": [
            {
                "region": _region(area.region),
                "status": area.status,
                "notes": area.notes,
                "last_reviewed_at": area.last_reviewed_at,
                "created_at": area.created_at,
                "updated_at": area.updated_at,
            }
            for area in saved_areas
        ],
        "buy_boxes": [
            {
                "name": box.name,
                "target_state": box.target_state,
                "target_city": box.target_city,
                "property_types": box.property_types,
                "min_price": box.min_price,
                "max_price": box.max_price,
                "min_bedrooms": box.min_bedrooms,
                "min_bathrooms": box.min_bathrooms,
                "min_square_feet": box.min_square_feet,
                "min_year_built": box.min_year_built,
                "down_payment_pct": box.down_payment_pct,
                "interest_rate_pct": box.interest_rate_pct,
                "loan_term_years": box.loan_term_years,
                "vacancy_rate_pct": box.vacancy_rate_pct,
                "min_monthly_cash_flow": box.min_monthly_cash_flow,
                "created_at": box.created_at,
                "updated_at": box.updated_at,
            }
            for box in buy_boxes
        ],
        "rent_comp_policy": (
            {
                "min_matching_comps": rent_comp_policy.min_matching_comps,
                "max_age_days": rent_comp_policy.max_age_days,
                "max_square_feet_variance_pct": rent_comp_policy.max_square_feet_variance_pct,
                "max_bathroom_variance": rent_comp_policy.max_bathroom_variance,
                "require_same_property_type": rent_comp_policy.require_same_property_type,
                "require_same_bedrooms": rent_comp_policy.require_same_bedrooms,
                "created_at": rent_comp_policy.created_at,
                "updated_at": rent_comp_policy.updated_at,
            }
            if rent_comp_policy
            else None
        ),
        "client_matters": [
            {
                "id": matter.id,
                "display_name": matter.display_name,
                "stage": matter.stage,
                "notes": matter.notes,
                "created_at": matter.created_at,
                "updated_at": matter.updated_at,
            }
            for matter in client_matters
        ],
        "action_items": [
            {
                "title": item.title,
                "notes": item.notes,
                "due_on": item.due_on,
                "priority": item.priority,
                "status": item.status,
                "completed_at": item.completed_at,
                "client_matter_id": item.client_matter_id,
                "listing_id": item.listing_id,
                "created_at": item.created_at,
                "updated_at": item.updated_at,
            }
            for item in action_items
        ],
        "listings": [_listing(listing) for listing in listings],
        "lenders": [{"name": lender.name, "notes": lender.notes} for lender in lenders],
        "area_briefs": [
            {
                "region": _region(brief.snapshot.region),
                "snapshot_as_of_date": brief.snapshot.as_of_date,
                "provider": brief.provider,
                "model": brief.model,
                "prompt_inputs": brief.prompt_inputs,
                "content": brief.content,
                "created_at": brief.created_at,
            }
            for brief in briefs
        ],
        "comparison_records": [
            {
                "name": record.name,
                "notes": record.notes,
                "snapshot": record.snapshot,
                "created_at": record.created_at,
            }
            for record in comparisons
        ],
    }


def to_json_safe(value):
    """Convert explicitly selected domain values to JSON primitives without ORM internals."""
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {str(key): to_json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_json_safe(item) for item in value]
    return value


def _region(region) -> dict | None:
    if region is None:
        return None
    return {"id": region.id, "name": region.name, "level": region.region_level, "state": region.state_abbr}


def _listing(listing: Listing) -> dict:
    return {
        "address": listing.full_address,
        "client_matter": (
            {"id": listing.client_matter.id, "display_name": listing.client_matter.display_name}
            if listing.client_matter
            else None
        ),
        "region": _region(listing.region),
        "list_price": listing.list_price,
        "listed_on": listing.listed_on,
        "actual_sale_price": listing.actual_sale_price,
        "actual_sold_on": listing.actual_sold_on,
        "achieved_monthly_rent": listing.achieved_monthly_rent,
        "achieved_rent_observed_on": listing.achieved_rent_observed_on,
        "outcome_notes": listing.outcome_notes,
        "property_type": listing.property_type,
        "bedrooms": listing.bedrooms,
        "bathrooms": listing.bathrooms,
        "square_feet": listing.square_feet,
        "year_built": listing.year_built,
        "estimated_monthly_rent": listing.estimated_monthly_rent,
        "annual_property_tax": listing.annual_property_tax,
        "annual_insurance": listing.annual_insurance,
        "monthly_hoa": listing.monthly_hoa,
        "monthly_property_management": listing.monthly_property_management,
        "monthly_utilities": listing.monthly_utilities,
        "monthly_maintenance": listing.monthly_maintenance,
        "monthly_capital_reserve": listing.monthly_capital_reserve,
        "monthly_turnover_reserve": listing.monthly_turnover_reserve,
        "rental_comparables": [
            {
                "address_label": comp.address_label,
                "city": comp.city,
                "state": comp.state,
                "postal_code": comp.postal_code,
                "property_type": comp.property_type,
                "bedrooms": comp.bedrooms,
                "bathrooms": comp.bathrooms,
                "square_feet": comp.square_feet,
                "monthly_rent": comp.monthly_rent,
                "monthly_adjustment": comp.monthly_adjustment,
                "adjustment_notes": comp.adjustment_notes,
                "observed_on": comp.observed_on,
                "source_label": comp.source_label,
                "source_url": comp.source_url,
                "notes": comp.notes,
            }
            for comp in listing.rental_comparables
        ],
        "notes": listing.notes,
        "loan_scenarios": [
            {
                "label": scenario.label,
                "lender": scenario.lender.name if scenario.lender else None,
                "down_payment": scenario.down_payment,
                "loan_term_years": scenario.loan_term_years,
                "interest_rate_pct": scenario.interest_rate_pct,
                "points": scenario.points,
                "lender_fees": scenario.lender_fees,
                "pmi_rate_pct": scenario.pmi_rate_pct,
            }
            for scenario in listing.loan_scenarios
        ],
        "decision_records": [
            {
                "status": decision.status,
                "notes": decision.notes,
                "buy_box_snapshot": decision.buy_box_snapshot,
                "underwriting_snapshot": decision.underwriting_snapshot,
                "created_at": decision.created_at,
            }
            for decision in listing.decisions
        ],
    }

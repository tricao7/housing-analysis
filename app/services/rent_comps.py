"""Transparent, conservative rental-comparable selection for agent workspaces."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from statistics import median
from typing import TYPE_CHECKING, Iterable

from app.models import Listing, RentalComparable

if TYPE_CHECKING:
    from app.models import RentCompPolicy


MIN_MATCHING_COMPARABLES = 3
MAX_COMP_AGE_DAYS = 180
MAX_SQUARE_FEET_VARIANCE = Decimal("0.25")
MAX_BATHROOM_VARIANCE = Decimal("0.5")
RENT_COMP_MATCHING_VERSION = "rent-comp-matching-v1"
EVIDENCE_QUALITY_VERSION = "rent-comp-evidence-v1"


@dataclass(frozen=True)
class RentCompCriteria:
    """Published matching standards, supplied explicitly to every rent-comp calculation."""

    min_matching_comps: int = MIN_MATCHING_COMPARABLES
    max_age_days: int = MAX_COMP_AGE_DAYS
    max_square_feet_variance_pct: Decimal = MAX_SQUARE_FEET_VARIANCE * Decimal("100")
    max_bathroom_variance: Decimal = MAX_BATHROOM_VARIANCE
    require_same_property_type: bool = True
    require_same_bedrooms: bool = True

    def snapshot(self) -> dict:
        return {
            "min_matching_comps": self.min_matching_comps,
            "max_age_days": self.max_age_days,
            "max_square_feet_variance_pct": float(self.max_square_feet_variance_pct),
            "max_bathroom_variance": float(self.max_bathroom_variance),
            "require_same_property_type": self.require_same_property_type,
            "require_same_bedrooms": self.require_same_bedrooms,
        }


def criteria_from_policy(policy: "RentCompPolicy | None") -> RentCompCriteria:
    """Map a persisted agent policy into a pure, calculation-safe criteria value."""
    if policy is None:
        return RentCompCriteria()
    return RentCompCriteria(
        min_matching_comps=policy.min_matching_comps,
        max_age_days=policy.max_age_days,
        max_square_feet_variance_pct=Decimal(str(policy.max_square_feet_variance_pct)),
        max_bathroom_variance=Decimal(str(policy.max_bathroom_variance)),
        require_same_property_type=policy.require_same_property_type,
        require_same_bedrooms=policy.require_same_bedrooms,
    )


@dataclass(frozen=True)
class RentCompSummary:
    """Evidence and result for a rent estimate, kept separate from underwriting."""

    total_count: int
    fresh_count: int
    matched_count: int
    median_monthly_rent: Decimal | None
    low_monthly_rent: Decimal | None
    high_monthly_rent: Decimal | None
    median_adjusted_monthly_rent: Decimal | None
    low_adjusted_monthly_rent: Decimal | None
    high_adjusted_monthly_rent: Decimal | None
    median_monthly_adjustment: Decimal | None
    adjusted_count: int
    median_rent_per_square_foot: Decimal | None
    suggested_monthly_rent: Decimal | None
    evidence_quality_score: int | None
    evidence_quality_label: str | None
    source_url_count: int
    distinct_source_count: int
    median_observation_age_days: int | None
    matching_ids: tuple[int, ...]
    assessments: tuple["RentCompAssessment", ...]
    criteria: RentCompCriteria
    reason: str | None


@dataclass(frozen=True)
class RentCompAssessment:
    """Explain whether one saved comp can support the current subject estimate.

    This is deliberately an audit result, not a ranking or an opinion about the comp's
    ultimate usefulness.  An agent can still retain a non-qualifying comp as context, but
    it must not silently affect the suggested rent.
    """

    comparable_id: int | None
    eligible: bool
    fresh: bool
    reasons: tuple[str, ...]
    square_feet_variance_pct: Decimal | None
    bathroom_difference: Decimal | None


def assessment_snapshot(assessment: RentCompAssessment | None) -> dict | None:
    """Return JSON-safe eligibility evidence for immutable decision/comparison records."""
    if assessment is None:
        return None
    return {
        "eligible": assessment.eligible,
        "fresh": assessment.fresh,
        "reasons": list(assessment.reasons),
        "square_feet_variance_pct": float(assessment.square_feet_variance_pct)
        if assessment.square_feet_variance_pct is not None
        else None,
        "bathroom_difference": float(assessment.bathroom_difference)
        if assessment.bathroom_difference is not None
        else None,
    }


def summarize_rent_comps(
    listing: Listing,
    comparables: Iterable[RentalComparable] | None = None,
    *,
    as_of: date | None = None,
    criteria: RentCompCriteria | None = None,
) -> RentCompSummary:
    """Return an estimate only when the supplied dated, like-for-like criteria are met.

    Defaults are deliberately conservative.  A saved agent policy can be stricter or selectively
    relax property-type/bedroom equivalence, but it is passed in explicitly and captured in every
    historical decision so no hidden configuration can alter past evidence.
    """
    as_of = as_of or date.today()
    criteria = criteria or RentCompCriteria()
    all_comps = list(comparables if comparables is not None else listing.rental_comparables)
    assessments = tuple(_assess_comparable(listing, comp, as_of=as_of, criteria=criteria) for comp in all_comps)
    fresh_comps = [comp for comp, assessment in zip(all_comps, assessments) if assessment.fresh]

    missing_subject = _missing_subject_attributes(listing, criteria)
    if missing_subject:
        return _empty_summary(
            total_count=len(all_comps),
            fresh_count=len(fresh_comps),
            assessments=assessments,
            criteria=criteria,
            reason="Add subject " + ", ".join(missing_subject) + " before matching rental comparables.",
        )

    matching = [comp for comp, assessment in zip(all_comps, assessments) if assessment.eligible]
    if len(matching) < criteria.min_matching_comps:
        return _empty_summary(
            total_count=len(all_comps),
            fresh_count=len(fresh_comps),
            matched_count=len(matching),
            matching_ids=tuple(comp.id for comp in matching if comp.id is not None),
            assessments=assessments,
            criteria=criteria,
            reason=(
                f"Need {criteria.min_matching_comps} recent matching comparables; "
                f"{len(matching)} currently qualify. Comparables must match property type and "
                "bedrooms when required and be within the configured square-footage variance."
            ),
        )

    rents = sorted(Decimal(comp.monthly_rent) for comp in matching)
    adjusted_rents = sorted(_adjusted_rent(comp) for comp in matching)
    per_square_foot = sorted(
        Decimal(comp.monthly_rent) / Decimal(comp.square_feet)
        for comp in matching
        if comp.square_feet and comp.square_feet > 0
    )
    median_rent = _money(median(rents))
    median_adjusted_rent = _money(median(adjusted_rents))
    quality_score, quality_label, source_url_count, distinct_source_count, median_age_days = (
        _evidence_quality(matching, as_of=as_of)
    )
    return RentCompSummary(
        total_count=len(all_comps),
        fresh_count=len(fresh_comps),
        matched_count=len(matching),
        median_monthly_rent=median_rent,
        low_monthly_rent=_money(rents[0]),
        high_monthly_rent=_money(rents[-1]),
        median_adjusted_monthly_rent=median_adjusted_rent,
        low_adjusted_monthly_rent=_money(adjusted_rents[0]),
        high_adjusted_monthly_rent=_money(adjusted_rents[-1]),
        median_monthly_adjustment=_money(median([_adjustment(comp) for comp in matching])),
        adjusted_count=sum(_adjustment(comp) != 0 for comp in matching),
        median_rent_per_square_foot=_money(median(per_square_foot)) if per_square_foot else None,
        suggested_monthly_rent=median_adjusted_rent,
        evidence_quality_score=quality_score,
        evidence_quality_label=quality_label,
        source_url_count=source_url_count,
        distinct_source_count=distinct_source_count,
        median_observation_age_days=median_age_days,
        matching_ids=tuple(comp.id for comp in matching if comp.id is not None),
        assessments=assessments,
        criteria=criteria,
        reason=None,
    )


def _empty_summary(
    *,
    total_count: int,
    fresh_count: int,
    matched_count: int = 0,
    matching_ids: tuple[int, ...] = (),
    assessments: tuple[RentCompAssessment, ...] = (),
    criteria: RentCompCriteria | None = None,
    reason: str,
) -> RentCompSummary:
    return RentCompSummary(
        total_count=total_count,
        fresh_count=fresh_count,
        matched_count=matched_count,
        median_monthly_rent=None,
        low_monthly_rent=None,
        high_monthly_rent=None,
        median_adjusted_monthly_rent=None,
        low_adjusted_monthly_rent=None,
        high_adjusted_monthly_rent=None,
        median_monthly_adjustment=None,
        adjusted_count=0,
        median_rent_per_square_foot=None,
        suggested_monthly_rent=None,
        evidence_quality_score=None,
        evidence_quality_label=None,
        source_url_count=0,
        distinct_source_count=0,
        median_observation_age_days=None,
        matching_ids=matching_ids,
        assessments=assessments,
        criteria=criteria or RentCompCriteria(),
        reason=reason,
    )


def _missing_subject_attributes(listing: Listing, criteria: RentCompCriteria) -> list[str]:
    missing = []
    if criteria.require_same_property_type and (not listing.property_type or not listing.property_type.strip()):
        missing.append("property type")
    if criteria.require_same_bedrooms and listing.bedrooms is None:
        missing.append("bedroom count")
    if not listing.square_feet or listing.square_feet <= 0:
        missing.append("square footage")
    return missing


def _assess_comparable(
    listing: Listing, comp: RentalComparable, *, as_of: date, criteria: RentCompCriteria
) -> RentCompAssessment:
    """Make every inclusion/exclusion criterion visible to the agent.

    Keeping this logic next to the estimation rule prevents the UI's explanation from drifting
    away from the actual calculation.  It also makes stale or malformed historical records
    visible without allowing them into a suggested-rent median.
    """

    reasons: list[str] = []
    age_days = (as_of - comp.observed_on).days if comp.observed_on else None
    fresh = age_days is not None and 0 <= age_days <= criteria.max_age_days
    if not fresh:
        if age_days is None:
            reasons.append("Missing observation date")
        elif age_days < 0:
            reasons.append("Observation date is in the future")
        else:
            reasons.append(f"Observed {age_days} days ago; limit is {criteria.max_age_days} days")

    square_feet_variance_pct: Decimal | None = None
    bathroom_difference: Decimal | None = None
    missing_subject = _missing_subject_attributes(listing, criteria)
    if missing_subject:
        reasons.append("Subject is missing " + ", ".join(missing_subject))
    else:
        if criteria.require_same_property_type:
            if not comp.property_type or not comp.property_type.strip():
                reasons.append("Missing property type")
            elif _normalized(comp.property_type) != _normalized(listing.property_type):
                reasons.append("Property type differs from subject")

        if criteria.require_same_bedrooms:
            if comp.bedrooms is None:
                reasons.append("Missing bedroom count")
            elif comp.bedrooms != listing.bedrooms:
                reasons.append("Bedroom count differs from subject")

        if not comp.square_feet or comp.square_feet <= 0:
            reasons.append("Missing square footage")
        else:
            subject_square_feet = Decimal(listing.square_feet)
            square_feet_variance_pct = (
                abs(Decimal(comp.square_feet) - subject_square_feet) / subject_square_feet * Decimal("100")
            )
            if square_feet_variance_pct > criteria.max_square_feet_variance_pct:
                reasons.append(
                    "Square footage differs by more than "
                    f"{criteria.max_square_feet_variance_pct.normalize():f}%"
                )

        if listing.bathrooms is not None:
            if comp.bathrooms is None:
                reasons.append("Missing bathroom count")
            else:
                bathroom_difference = abs(Decimal(str(comp.bathrooms)) - Decimal(str(listing.bathrooms)))
                if bathroom_difference > criteria.max_bathroom_variance:
                    reasons.append(
                        "Bathroom count differs by more than "
                        f"{criteria.max_bathroom_variance.normalize():f}"
                    )

    if not _has_positive_adjusted_rent(comp):
        reasons.append("Observed rent plus adjustment must be above $0")

    return RentCompAssessment(
        comparable_id=comp.id,
        eligible=not reasons,
        fresh=fresh,
        reasons=tuple(reasons),
        square_feet_variance_pct=(
            square_feet_variance_pct.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
            if square_feet_variance_pct is not None
            else None
        ),
        bathroom_difference=bathroom_difference,
    )


def _adjustment(comp: RentalComparable) -> Decimal:
    return Decimal(comp.monthly_adjustment or 0)


def _adjusted_rent(comp: RentalComparable) -> Decimal:
    adjusted = Decimal(comp.monthly_rent) + _adjustment(comp)
    return adjusted


def _has_positive_adjusted_rent(comp: RentalComparable) -> bool:
    """Defend the read path from malformed historical records outside form/import validation."""
    return _adjusted_rent(comp) > 0


def _evidence_quality(
    matching: list[RentalComparable], *, as_of: date
) -> tuple[int, str, int, int, int]:
    """Score only the auditability of already-eligible comps, never the rent outcome.

    The score is deliberately straightforward for an agent to reproduce: more qualifying
    comps, newer observations, traceable source links, source diversity, and fewer manual
    adjustments improve the evidence quality. It does not assert that a linked source is
    correct and it does not replace independent comp review.
    """
    count = len(matching)
    source_url_count = sum(bool((comp.source_url or "").strip()) for comp in matching)
    distinct_source_count = len(
        {_normalized(comp.source_label) for comp in matching if (comp.source_label or "").strip()}
    )
    median_age_days = int(median([(as_of - comp.observed_on).days for comp in matching]))
    adjusted_count = sum(_adjustment(comp) != 0 for comp in matching)

    count_points = min(40, 30 + max(0, count - MIN_MATCHING_COMPARABLES) * 5)
    recency_points = 25 if median_age_days <= 30 else 18 if median_age_days <= 60 else 10 if median_age_days <= 120 else 5
    source_link_points = _round_half_up(Decimal(source_url_count * 20) / Decimal(count))
    source_diversity_points = 10 if distinct_source_count >= 2 else 4
    adjustment_points = 10 if adjusted_count == 0 else 7 if adjusted_count * 2 < count else 3
    score = min(
        100,
        count_points + recency_points + source_link_points + source_diversity_points + adjustment_points,
    )
    label = "Strong" if score >= 85 else "Sufficient" if score >= 70 else "Limited"
    return score, label, source_url_count, distinct_source_count, median_age_days


def _normalized(value: str | None) -> str:
    return " ".join((value or "").casefold().split())


def _money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _round_half_up(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))

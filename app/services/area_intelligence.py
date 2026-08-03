"""Transparent market-selection scorecards built only from stored observations."""

from __future__ import annotations

from datetime import date

from sqlalchemy import select

from app.extensions import db
from app.models import (
    AreaRecommendation,
    AreaSnapshot,
    FactorSource,
    MarketFactor,
    Region,
    RegionLevel,
)

SCORING_VERSION = "opportunity-v1"
PILLAR_WEIGHTS = {"growth": 0.35, "rental_demand": 0.25, "affordability": 0.20, "risk": 0.20}
STALE_AFTER_DAYS = 120


def build_snapshot(region: Region, *, persist: bool = True) -> AreaSnapshot | None:
    """Create an auditable score from local data; never substitute missing values optimistically."""
    factors = db.session.execute(
        select(MarketFactor).where(MarketFactor.region_id == region.id).order_by(MarketFactor.as_of_date)
    ).scalars().all()
    series: dict[str, list[MarketFactor]] = {}
    for factor in factors:
        series.setdefault(factor.series_code, []).append(factor)
    zhvi = series.get("ZHVI", [])
    if not zhvi:
        return None

    latest_price = zhvi[-1]
    as_of = latest_price.as_of_date
    missing: list[str] = []
    evidence: list[dict] = [_evidence(latest_price, "Home value trend is the anchor signal.")]
    inputs: dict[str, float | str | None] = {"zhvi": latest_price.value}
    price_12mo = _change(zhvi, 12)
    if price_12mo is None:
        missing.append("12-month home-value history")
    else:
        inputs["price_appreciation_12mo"] = price_12mo
        evidence.append(_evidence(zhvi[-13], "Used as the 12-month home-value baseline."))
    growth = _clamp(50 + (price_12mo or -0.10) * 500)

    zori = series.get("ZORI", [])
    rent_12mo = _change(zori, 12)
    median_rent = _latest(series.get("MEDIAN_GROSS_RENT", [])) or _state_factor(
        region.state_abbr, "MEDIAN_GROSS_RENT"
    )
    hud_rent = _latest(series.get("HUD_FMR_2BR", [])) or _state_factor(
        region.state_abbr, "HUD_FMR_2BR"
    )
    rent_benchmark = hud_rent or median_rent
    if not zori or rent_12mo is None:
        missing.append("12-month rental-price history")
        if rent_benchmark and latest_price.value:
            rent_to_price_pct = rent_benchmark.value * 12 / latest_price.value * 100
            inputs["rent_benchmark"] = rent_benchmark.value
            inputs["gross_rent_to_price_pct"] = rent_to_price_pct
            evidence.append(_evidence(
                rent_benchmark,
                "HUD fair-market rent or ACS median rent provides a conservative rental-yield proxy.",
            ))
            rental = _clamp(20 + rent_to_price_pct * 10)
        else:
            missing.append("median gross rent")
            rental = 0.0
    else:
        inputs["zori"] = zori[-1].value
        inputs["rent_appreciation_12mo"] = rent_12mo
        evidence.extend((_evidence(zori[-1], "Rental trend supports demand assessment."), _evidence(zori[-13], "Used as the 12-month rent baseline.")))
        rental = _clamp(50 + rent_12mo * 500)

    income = _latest(series.get("MEDIAN_HOUSEHOLD_INCOME", [])) or _state_factor(
        region.state_abbr, "MEDIAN_HOUSEHOLD_INCOME"
    )
    mortgage = _national_factor("MORTGAGE30US")
    if income is None:
        missing.append("median household income")
    if mortgage is None:
        missing.append("current mortgage-rate context")
    if income:
        inputs["median_household_income"] = income.value
        evidence.append(_evidence(income, "Income is used to assess price affordability."))
    if mortgage:
        inputs["mortgage30us"] = mortgage.value
        evidence.append(_evidence(mortgage, "National mortgage rate contextualizes financing pressure."))
    price_to_income = latest_price.value / income.value if income and income.value else None
    affordability = _clamp(100 - ((price_to_income or 20) * 4) - ((mortgage.value if mortgage else 10) * 2))

    volatility = _volatility(zhvi)
    unemployment = _latest(series.get("BLS_UNEMPLOYMENT_RATE", [])) or _latest(
        [factor for key, values in series.items() if key.endswith("UR") for factor in values]
    ) or _state_factor(region.state_abbr, f"{region.state_abbr}UR" if region.state_abbr else "")
    if volatility is None:
        missing.append("12-month home-value volatility")
    if unemployment is None:
        missing.append("local unemployment")
    if volatility is not None:
        inputs["price_volatility_12mo"] = volatility
    if unemployment is not None:
        inputs["unemployment_rate"] = unemployment.value
        evidence.append(_evidence(unemployment, "Local unemployment is a downside-risk signal."))
    fema_risk = _latest(series.get("FEMA_RISK_SCORE", [])) or _state_factor(
        region.state_abbr, "FEMA_RISK_SCORE"
    )
    if fema_risk:
        inputs["fema_risk_score"] = fema_risk.value
        evidence.append(_evidence(fema_risk, "FEMA National Risk Index adds a long-horizon hazard signal."))
    risk = _clamp(
        100
        - ((volatility or 0.20) * 1000)
        - ((unemployment.value if unemployment else 12) * 3)
        - ((fema_risk.value if fema_risk else 0) * 0.20)
    )

    _append_professional_evidence(series, inputs, evidence)

    pillars = {"growth": growth, "rental_demand": rental, "affordability": affordability, "risk": risk}
    opportunity = sum(pillars[key] * weight for key, weight in PILLAR_WEIGHTS.items())
    freshest = max(f.as_of_date for f in factors)
    freshness_days = max(0, (date.today() - freshest).days)
    required_count = 6
    coverage = (required_count - len(missing)) / required_count
    confidence = _clamp(coverage * 100 - max(0, freshness_days - STALE_AFTER_DAYS) * 0.08)
    if confidence < 45 or opportunity < 40:
        recommendation = AreaRecommendation.AVOID
    elif opportunity >= 65 and confidence >= 65:
        recommendation = AreaRecommendation.FOCUS
    else:
        recommendation = AreaRecommendation.MONITOR

    snapshot = AreaSnapshot(
        region_id=region.id, as_of_date=as_of, scoring_version=SCORING_VERSION,
        opportunity_score=round(opportunity, 1), confidence_score=round(confidence, 1),
        growth_score=round(growth, 1), rental_demand_score=round(rental, 1),
        affordability_score=round(affordability, 1), risk_score=round(risk, 1),
        recommendation=recommendation, freshness_days=freshness_days, missing_inputs=missing,
        evidence=evidence, inputs=inputs,
    )
    if persist:
        existing = db.session.scalar(select(AreaSnapshot).where(
            AreaSnapshot.region_id == region.id, AreaSnapshot.as_of_date == as_of,
            AreaSnapshot.scoring_version == SCORING_VERSION,
        ))
        if existing:
            for column in ("opportunity_score", "confidence_score", "growth_score", "rental_demand_score", "affordability_score", "risk_score", "recommendation", "freshness_days", "missing_inputs", "evidence", "inputs"):
                setattr(existing, column, getattr(snapshot, column))
            snapshot = existing
        else:
            db.session.add(snapshot)
        db.session.commit()
    return snapshot


def current_snapshots(
    levels: tuple[RegionLevel, ...] = (RegionLevel.METRO, RegionLevel.ZIP)
) -> list[AreaSnapshot]:
    """Return persisted scorecards, building an initial set only when none exists.

    Dashboard reads stay fast after the first refresh; a full region-by-region recomputation
    belongs to the scheduled worker rather than a normal browser request.
    """
    snapshots = db.session.execute(
        select(AreaSnapshot)
        .join(Region)
        .where(
            Region.region_level.in_(levels),
            AreaSnapshot.scoring_version == SCORING_VERSION,
        )
    ).scalars().all()
    snapshot_region_ids = {snapshot.region_id for snapshot in snapshots}
    missing_query = select(Region).where(Region.region_level.in_(levels))
    if snapshot_region_ids:
        missing_query = missing_query.where(Region.id.not_in(snapshot_region_ids))
    missing_regions = db.session.execute(missing_query).scalars().all()
    snapshots.extend(
        snapshot for region in missing_regions if (snapshot := build_snapshot(region))
    )
    return _sort_snapshots(snapshots)


def refresh_area_snapshots(levels: tuple[RegionLevel, ...] = (RegionLevel.METRO,)) -> int:
    """Recompute persisted scorecards for the scheduled refresh workflow."""
    regions = db.session.execute(
        select(Region).where(Region.region_level.in_(levels))
    ).scalars().all()
    return sum(1 for region in regions if build_snapshot(region))


def _sort_snapshots(snapshots: list[AreaSnapshot]) -> list[AreaSnapshot]:
    return sorted(snapshots, key=lambda s: (s.recommendation == AreaRecommendation.FOCUS, s.opportunity_score, s.confidence_score), reverse=True)


def _latest(values: list[MarketFactor]) -> MarketFactor | None:
    return values[-1] if values else None


def _change(values: list[MarketFactor], periods: int) -> float | None:
    if len(values) <= periods or values[-periods - 1].value == 0:
        return None
    return values[-1].value / values[-periods - 1].value - 1


def _volatility(values: list[MarketFactor]) -> float | None:
    if len(values) < 13:
        return None
    changes = [values[i].value / values[i - 1].value - 1 for i in range(len(values) - 11, len(values)) if values[i - 1].value]
    if not changes:
        return None
    mean = sum(changes) / len(changes)
    return (sum((value - mean) ** 2 for value in changes) / len(changes)) ** 0.5


def _national_factor(series_code: str) -> MarketFactor | None:
    return db.session.scalar(select(MarketFactor).join(Region).where(
        Region.region_level == "country", MarketFactor.source == FactorSource.FRED,
        MarketFactor.series_code == series_code,
    ).order_by(MarketFactor.as_of_date.desc()))


def _state_factor(state_abbr: str | None, series_code: str) -> MarketFactor | None:
    """Use public state-level context for metros/ZIPs when finer geography is unavailable."""
    if not state_abbr or not series_code:
        return None
    return db.session.scalar(
        select(MarketFactor)
        .join(Region)
        .where(
            Region.region_level == "state",
            Region.state_abbr == state_abbr,
            MarketFactor.series_code == series_code,
        )
        .order_by(MarketFactor.as_of_date.desc())
    )


def _evidence(factor: MarketFactor, rationale: str) -> dict:
    return {"series": factor.series_code, "source": factor.source.value, "as_of": factor.as_of_date.isoformat(), "value": factor.value, "unit": factor.unit, "rationale": rationale}


def _append_professional_evidence(
    series: dict[str, list[MarketFactor]], inputs: dict, evidence: list[dict]
) -> None:
    """Surface supplementary supply, price-validation, and lending evidence when loaded."""
    rationales = {
        "BPS_PERMITS_TOTAL": "Census building permits indicate the local supply pipeline.",
        "BPS_PERMITS_SINGLE_FAMILY": "Single-family permits distinguish ownership supply growth.",
        "BPS_PERMITS_MULTIFAMILY": "Multifamily permits provide rental-supply context.",
        "FHFA_HPI": "FHFA HPI independently cross-checks the Zillow home-value trend.",
        "HMDA_APPLICATIONS": "HMDA applications indicate mortgage demand in the observed geography.",
        "HMDA_ORIGINATIONS": "HMDA originations show completed mortgage-market activity.",
        "HMDA_DENIAL_RATE": "HMDA denial rate provides credit-tightening context.",
        "BLS_EMPLOYMENT": "BLS employment supplies local labor-market scale.",
        "BLS_LABOR_FORCE": "BLS labor force supports employment-demand context.",
    }
    for code, rationale in rationales.items():
        factor = _latest(series.get(code, []))
        if factor is None:
            continue
        inputs[code.lower()] = factor.value
        evidence.append(_evidence(factor, rationale))


def _clamp(value: float) -> float:
    return max(0.0, min(100.0, value))

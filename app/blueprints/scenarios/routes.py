"""Compare lender loan quotes for a single listing.

Every route in this blueprint is scoped under /listings/<listing_id>/scenarios (see the
url_prefix in app/__init__.py), so `listing_id` arrives as a URL parameter automatically.
"""

from flask import abort, flash, redirect, render_template, url_for
from flask_login import current_user, login_required

from app.blueprints.scenarios import bp
from app.blueprints.scenarios.forms import LoanScenarioForm
from app.extensions import db
from app.models import FactorSource, Listing, LoanScenario, MarketFactor, Region, RegionLevel
from app.services import mortgage


def _get_listing_or_404(listing_id: int) -> Listing:
    listing = db.session.get(Listing, listing_id)
    if listing is None or listing.user_id != current_user.id:
        abort(404)
    return listing


def _national_benchmark_rate() -> tuple[float, str] | None:
    """Latest FRED 30yr fixed mortgage rate, attached to the country-level Region.

    Returns (rate_pct, as_of_iso_date) or None if `flask ingest-fred` hasn't been run yet.
    """
    row = db.session.execute(
        db.select(MarketFactor)
        .join(Region, MarketFactor.region_id == Region.id)
        .where(
            Region.region_level == RegionLevel.COUNTRY,
            MarketFactor.source == FactorSource.FRED,
            MarketFactor.series_code == "MORTGAGE30US",
        )
        .order_by(MarketFactor.as_of_date.desc())
        .limit(1)
    ).scalar_one_or_none()
    return (row.value, row.as_of_date.isoformat()) if row else None


@bp.route("/")
@login_required
def compare(listing_id: int):
    listing = _get_listing_or_404(listing_id)
    summaries = [
        (scenario, mortgage.summarize_scenario(
            home_value=float(listing.list_price),
            down_payment=float(scenario.down_payment),
            annual_rate_pct=scenario.interest_rate_pct,
            term_years=scenario.loan_term_years,
            points=scenario.points or 0,
            lender_fees=float(scenario.lender_fees or 0),
            pmi_rate_pct=scenario.pmi_rate_pct or 0,
        ))
        for scenario in listing.loan_scenarios
    ]
    return render_template(
        "scenarios/compare.html",
        listing=listing,
        summaries=summaries,
        benchmark=_national_benchmark_rate(),
    )


@bp.route("/new", methods=["GET", "POST"])
@login_required
def new(listing_id: int):
    listing = _get_listing_or_404(listing_id)
    form = LoanScenarioForm()
    if form.validate_on_submit():
        scenario = LoanScenario(listing_id=listing.id)
        _apply_form(form, scenario)
        db.session.add(scenario)
        db.session.commit()
        flash(f"Added scenario \"{scenario.label}\".", "success")
        return redirect(url_for("scenarios.compare", listing_id=listing.id))
    return render_template("scenarios/form.html", form=form, listing=listing, scenario=None)


@bp.route("/<int:scenario_id>")
@login_required
def detail(listing_id: int, scenario_id: int):
    listing = _get_listing_or_404(listing_id)
    scenario = _get_scenario_or_404(listing, scenario_id)
    summary = mortgage.summarize_scenario(
        home_value=float(listing.list_price),
        down_payment=float(scenario.down_payment),
        annual_rate_pct=scenario.interest_rate_pct,
        term_years=scenario.loan_term_years,
        points=scenario.points or 0,
        lender_fees=float(scenario.lender_fees or 0),
        pmi_rate_pct=scenario.pmi_rate_pct or 0,
    )
    return render_template(
        "scenarios/detail.html",
        listing=listing,
        scenario=scenario,
        summary=summary,
        benchmark=_national_benchmark_rate(),
    )


@bp.route("/<int:scenario_id>/edit", methods=["GET", "POST"])
@login_required
def edit(listing_id: int, scenario_id: int):
    listing = _get_listing_or_404(listing_id)
    scenario = _get_scenario_or_404(listing, scenario_id)

    form = LoanScenarioForm(obj=scenario)
    if form.validate_on_submit():
        _apply_form(form, scenario)
        db.session.commit()
        flash("Scenario updated.", "success")
        return redirect(url_for("scenarios.compare", listing_id=listing.id))
    return render_template("scenarios/form.html", form=form, listing=listing, scenario=scenario)


@bp.route("/<int:scenario_id>/delete", methods=["POST"])
@login_required
def delete(listing_id: int, scenario_id: int):
    listing = _get_listing_or_404(listing_id)
    scenario = _get_scenario_or_404(listing, scenario_id)
    db.session.delete(scenario)
    db.session.commit()
    flash("Scenario deleted.", "success")
    return redirect(url_for("scenarios.compare", listing_id=listing.id))


def _get_scenario_or_404(listing: Listing, scenario_id: int) -> LoanScenario:
    scenario = db.session.get(LoanScenario, scenario_id)
    if scenario is None or scenario.listing_id != listing.id:
        abort(404)
    return scenario


def _apply_form(form: LoanScenarioForm, scenario: LoanScenario) -> None:
    scenario.label = form.label.data
    scenario.lender_id = form.resolve_lender_id()
    scenario.down_payment = form.down_payment.data
    scenario.loan_term_years = form.loan_term_years.data
    scenario.interest_rate_pct = form.interest_rate_pct.data
    scenario.points = form.points.data or 0
    scenario.lender_fees = form.lender_fees.data or 0
    scenario.pmi_rate_pct = form.pmi_rate_pct.data or 0

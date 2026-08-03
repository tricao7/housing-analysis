"""CRUD for manually-tracked home listings and private rental-comparable evidence."""

from datetime import date

from flask import Response, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from app.blueprints.listings import bp
from app.blueprints.listings.forms import (
    ListingDecisionForm,
    ListingComparisonSaveForm,
    ListingForm,
    ListingOutcomeForm,
    PropertyDiligenceForm,
    RentCompApplyForm,
    RentalComparableAdjustmentForm,
    RentalComparableImportForm,
    RentalComparableForm,
)
from app.extensions import db
from app.models import (
    BuyBox,
    ClientMatter,
    Listing,
    ListingComparisonRecord,
    ListingDecision,
    ListingDecisionStatus,
    RentalComparable,
)
from app.services.buy_box import evaluate_listing
from app.services.decision_records import create_decision
from app.services.listing_outcomes import summarize_listing_outcome
from app.services.listing_comparison import build_listing_comparisons
from app.services.comparison_records import build_comparison_snapshot
from app.services.listing_pipeline import build_listing_pipeline
from app.services.property_diligence import (
    build_property_diligence,
    create_missing_property_diligence_items,
)
from app.services.rent_comps import criteria_from_policy, summarize_rent_comps
from app.services.rent_comp_import import (
    RENT_COMP_CSV_TEMPLATE,
    insert_rental_comp_rows,
    parse_rental_comp_csv,
)


@bp.route("/")
@login_required
def index():
    search = (request.args.get("q") or "").strip()
    selected_client_id = request.args.get("client_id", type=int)
    selected_status = request.args.get("decision_status") or ""
    allowed_statuses = {"no_decision", *(status.value for status in ListingDecisionStatus)}
    if selected_status not in allowed_statuses:
        selected_status = ""

    client_matters = db.session.execute(
        db.select(ClientMatter)
        .where(ClientMatter.user_id == current_user.id)
        .order_by(ClientMatter.display_name)
    ).scalars().all()
    client_ids = {matter.id for matter in client_matters}
    if selected_client_id and selected_client_id not in client_ids:
        abort(404)

    query = db.select(Listing).where(Listing.user_id == current_user.id)
    if search:
        pattern = f"%{search}%"
        query = query.where(
            or_(
                Listing.address_line1.ilike(pattern),
                Listing.city.ilike(pattern),
                Listing.postal_code.ilike(pattern),
                Listing.property_type.ilike(pattern),
            )
        )
    if selected_client_id:
        query = query.where(Listing.client_matter_id == selected_client_id)
    listings = db.session.execute(query.order_by(Listing.created_at.desc())).scalars().all()
    if selected_status == "no_decision":
        listings = [listing for listing in listings if not listing.decisions]
    elif selected_status:
        listings = [
            listing
            for listing in listings
            if listing.decisions and listing.decisions[0].status.value == selected_status
        ]
    return render_template(
        "listings/index.html",
        listings=listings,
        client_matters=client_matters,
        search=search,
        selected_client_id=selected_client_id or 0,
        selected_status=selected_status,
        decision_statuses=("no_decision", *(status.value for status in ListingDecisionStatus)),
    )


@bp.get("/compare")
@login_required
def compare():
    """Compare two to five private candidate properties under one optional buy box."""
    listing_ids = _compare_listing_ids(request.args)
    if len(listing_ids) < 2:
        flash("Select at least two private listings to compare.", "error")
        return redirect(url_for("listings.index"))
    if len(listing_ids) > 5:
        abort(400)
    listings, buy_boxes, buy_box = _comparison_selection(listing_ids, request.args.get("buy_box_id", type=int))
    comparisons = build_listing_comparisons(
        listings, buy_box=buy_box, rent_comp_criteria=criteria_from_policy(current_user.rent_comp_policy)
    )
    return render_template(
        "listings/compare.html",
        comparisons=comparisons,
        buy_boxes=buy_boxes,
        selected_buy_box=buy_box,
        listing_ids=listing_ids,
        save_form=ListingComparisonSaveForm(),
    )


@bp.get("/pipeline")
@login_required
def pipeline():
    """Show the signed-in agent's documented property research flow without CRM contact data."""
    listings = db.session.execute(
        db.select(Listing).where(Listing.user_id == current_user.id).order_by(Listing.updated_at.desc())
    ).scalars().all()
    return render_template("listings/pipeline.html", columns=build_listing_pipeline(listings), today=date.today())


@bp.post("/comparisons")
@login_required
def save_comparison():
    """Save an immutable, owner-scoped capture of the current shortlist comparison."""
    form = ListingComparisonSaveForm()
    listing_ids = _compare_listing_ids(request.form)
    if len(listing_ids) < 2:
        flash("Select at least two private listings before saving a comparison.", "error")
        return redirect(url_for("listings.index"))
    if len(listing_ids) > 5:
        abort(400)
    if not form.validate_on_submit():
        flash("A comparison name is required to save this evidence.", "error")
        return redirect(url_for("listings.compare", listing_ids=listing_ids))
    buy_box_id = _optional_positive_int(request.form.get("buy_box_id"))
    listings, _, buy_box = _comparison_selection(listing_ids, buy_box_id)
    record = ListingComparisonRecord(
        user_id=current_user.id,
        name=form.name.data.strip(),
        notes=form.notes.data.strip() if form.notes.data else None,
        snapshot=build_comparison_snapshot(
            build_listing_comparisons(
                listings, buy_box=buy_box, rent_comp_criteria=criteria_from_policy(current_user.rent_comp_policy)
            ),
            buy_box,
        ),
    )
    db.session.add(record)
    db.session.commit()
    flash("Immutable comparison record saved with its current evidence.", "success")
    return redirect(url_for("listings.comparison_detail", comparison_id=record.id))


@bp.get("/comparisons")
@login_required
def comparison_records():
    records = db.session.execute(
        db.select(ListingComparisonRecord)
        .where(ListingComparisonRecord.user_id == current_user.id)
        .order_by(ListingComparisonRecord.created_at.desc())
    ).scalars().all()
    return render_template("listings/comparison_records.html", records=records)


@bp.get("/comparisons/<int:comparison_id>")
@login_required
def comparison_detail(comparison_id: int):
    return render_template("listings/comparison_detail.html", record=_get_comparison_record_or_404(comparison_id))


@bp.get("/comparisons/<int:comparison_id>/report")
@login_required
def comparison_report(comparison_id: int):
    return render_template("listings/comparison_report.html", record=_get_comparison_record_or_404(comparison_id))


@bp.post("/comparisons/<int:comparison_id>/delete")
@login_required
def delete_comparison(comparison_id: int):
    record = _get_comparison_record_or_404(comparison_id)
    db.session.delete(record)
    db.session.commit()
    flash("Comparison record deleted.", "success")
    return redirect(url_for("listings.comparison_records"))


@bp.route("/new", methods=["GET", "POST"])
@login_required
def new():
    form = ListingForm(user_id=current_user.id)
    if form.validate_on_submit():
        listing = Listing(user_id=current_user.id)
        _apply_form(form, listing)
        db.session.add(listing)
        db.session.commit()
        flash(f"Added listing at {listing.full_address}.", "success")
        return redirect(url_for("listings.detail", listing_id=listing.id))
    return render_template("listings/form.html", form=form, listing=None)


@bp.route("/<int:listing_id>")
@login_required
def detail(listing_id: int):
    listing = _get_listing_or_404(listing_id)
    if listing is None:
        abort(404)
    buy_boxes = db.session.execute(
        db.select(BuyBox).where(BuyBox.user_id == current_user.id).order_by(BuyBox.updated_at.desc())
    ).scalars().all()
    rent_comp_summary = summarize_rent_comps(listing, criteria=criteria_from_policy(current_user.rent_comp_policy))
    return render_template(
        "listings/detail.html",
        listing=listing,
        buy_box_fits=[evaluate_listing(listing, buy_box) for buy_box in buy_boxes],
        decision_form=ListingDecisionForm(user_id=current_user.id),
        rent_comp_summary=rent_comp_summary,
        rent_comp_assessments={assessment.comparable_id: assessment for assessment in rent_comp_summary.assessments},
        rent_comp_apply_form=RentCompApplyForm(),
        diligence=build_property_diligence(listing.action_items),
        diligence_form=PropertyDiligenceForm(),
        outcome_summary=summarize_listing_outcome(listing),
    )


@bp.get("/<int:listing_id>/report")
@login_required
def report(listing_id: int):
    """Render a private, browser-printable property decision report for an agent handoff."""
    listing = _get_listing_or_404(listing_id)
    buy_boxes = db.session.execute(
        db.select(BuyBox).where(BuyBox.user_id == current_user.id).order_by(BuyBox.updated_at.desc())
    ).scalars().all()
    rent_comp_summary = summarize_rent_comps(listing, criteria=criteria_from_policy(current_user.rent_comp_policy))
    return render_template(
        "listings/report.html",
        listing=listing,
        generated_on=date.today(),
        rent_comp_summary=rent_comp_summary,
        rent_comp_assessments={assessment.comparable_id: assessment for assessment in rent_comp_summary.assessments},
        buy_box_fits=[evaluate_listing(listing, buy_box) for buy_box in buy_boxes],
        latest_decision=listing.decisions[0] if listing.decisions else None,
        outcome_summary=summarize_listing_outcome(listing),
    )


@bp.route("/<int:listing_id>/edit", methods=["GET", "POST"])
@login_required
def edit(listing_id: int):
    listing = _get_listing_or_404(listing_id)

    form = ListingForm(obj=listing, user_id=current_user.id)
    if form.validate_on_submit():
        _apply_form(form, listing)
        db.session.commit()
        flash("Listing updated.", "success")
        return redirect(url_for("listings.detail", listing_id=listing.id))
    return render_template("listings/form.html", form=form, listing=listing)


@bp.route("/<int:listing_id>/outcome", methods=["GET", "POST"])
@login_required
def record_outcome(listing_id: int):
    """Store later sale/rent facts privately so an agent can learn from prior decisions."""
    listing = _get_listing_or_404(listing_id)
    form = ListingOutcomeForm(obj=listing)
    if form.validate_on_submit():
        listing.actual_sale_price = form.actual_sale_price.data
        listing.actual_sold_on = form.actual_sold_on.data
        listing.achieved_monthly_rent = form.achieved_monthly_rent.data
        listing.achieved_rent_observed_on = form.achieved_rent_observed_on.data
        listing.outcome_notes = form.outcome_notes.data.strip() if form.outcome_notes.data else None
        db.session.commit()
        flash("Property outcome saved as private, dated evidence.", "success")
        return redirect(url_for("listings.detail", listing_id=listing.id))
    return render_template(
        "listings/outcome_form.html",
        form=form,
        listing=listing,
        outcome_summary=summarize_listing_outcome(listing),
    )


@bp.route("/<int:listing_id>/delete", methods=["POST"])
@login_required
def delete(listing_id: int):
    listing = _get_listing_or_404(listing_id)
    db.session.delete(listing)
    db.session.commit()
    flash("Listing deleted.", "success")
    return redirect(url_for("listings.index"))


@bp.route("/<int:listing_id>/forecast", methods=["POST"])
@login_required
def forecast(listing_id: int):
    """Create a reproducible ZIP-market appreciation forecast for this listing."""
    from app.services.backtesting import forecast_listing

    listing = _get_listing_or_404(listing_id)
    try:
        report = forecast_listing(listing)
    except (RuntimeError, ValueError) as error:
        flash(str(error), "error")
    else:
        label = "backtest outcome" if report.actual_zip_appreciation is not None else "forecast"
        flash(f"Saved {label} using model {report.model_version}.", "success")
    return redirect(url_for("listings.detail", listing_id=listing.id))


@bp.post("/<int:listing_id>/diligence")
@login_required
def create_property_diligence(listing_id: int):
    """Add missing private research follow-ups without duplicating task history."""
    listing = _get_listing_or_404(listing_id)
    form = PropertyDiligenceForm()
    if not form.validate_on_submit():
        abort(400)
    action_items = create_missing_property_diligence_items(listing, today=date.today())
    if action_items:
        db.session.add_all(action_items)
        db.session.commit()
        flash(f"Added {len(action_items)} property-diligence follow-up{'s' if len(action_items) != 1 else ''}.", "success")
    else:
        flash("Every standard property-diligence follow-up is already in this workspace.", "success")
    return redirect(url_for("listings.detail", listing_id=listing.id))


@bp.post("/<int:listing_id>/decisions")
@login_required
def record_decision(listing_id: int):
    listing = _get_listing_or_404(listing_id)
    form = ListingDecisionForm(user_id=current_user.id)
    if not form.validate_on_submit():
        flash("Could not record the decision. Please check the fields.", "error")
        return redirect(url_for("listings.detail", listing_id=listing.id))
    buy_box_id = form.buy_box_id_or_none()
    buy_box = db.session.get(BuyBox, buy_box_id) if buy_box_id else None
    try:
        decision = create_decision(
            user=current_user,
            listing=listing,
            status=ListingDecisionStatus(form.status.data),
            notes=form.notes.data,
            buy_box=buy_box,
        )
    except ValueError as error:
        flash(str(error), "error")
    else:
        db.session.add(decision)
        db.session.commit()
        flash("Decision record saved with its current underwriting evidence.", "success")
    return redirect(url_for("listings.detail", listing_id=listing.id))


@bp.route("/<int:listing_id>/rent-comps/new", methods=["GET", "POST"])
@login_required
def new_rent_comp(listing_id: int):
    listing = _get_listing_or_404(listing_id)
    form = RentalComparableForm()
    if form.validate_on_submit():
        comparable = RentalComparable(user_id=current_user.id, listing_id=listing.id)
        form.populate_obj(comparable)
        comparable.state = comparable.state.upper()
        db.session.add(comparable)
        db.session.commit()
        flash("Rental comparable saved as private workspace evidence.", "success")
        return redirect(url_for("listings.detail", listing_id=listing.id))
    if not form.is_submitted():
        form.city.data = listing.city
        form.state.data = listing.state
        form.postal_code.data = listing.postal_code
        form.property_type.data = listing.property_type
        form.bedrooms.data = listing.bedrooms
        form.bathrooms.data = listing.bathrooms
        form.observed_on.data = date.today()
    return render_template("listings/rent_comp_form.html", form=form, listing=listing)


@bp.route("/<int:listing_id>/rent-comps/<int:comparable_id>/adjust", methods=["GET", "POST"])
@login_required
def adjust_rent_comp(listing_id: int, comparable_id: int):
    """Add an explicit adjustment without modifying the observed source evidence."""
    listing = _get_listing_or_404(listing_id)
    comparable = _get_rent_comp_or_404(listing, comparable_id)
    form = RentalComparableAdjustmentForm(comparable.monthly_rent, obj=comparable)
    if form.validate_on_submit():
        comparable.monthly_adjustment = form.monthly_adjustment.data or 0
        comparable.adjustment_notes = form.adjustment_notes.data.strip() if form.adjustment_notes.data else None
        db.session.commit()
        flash("Rental-comp adjustment saved alongside the observed source rent.", "success")
        return redirect(url_for("listings.detail", listing_id=listing.id))
    return render_template("listings/rent_comp_adjustment_form.html", form=form, listing=listing, comparable=comparable)


@bp.route("/<int:listing_id>/rent-comps/import", methods=["GET", "POST"])
@login_required
def import_rent_comps(listing_id: int):
    """Import one vetted comp CSV atomically into the current user's private listing."""
    listing = _get_listing_or_404(listing_id)
    form = RentalComparableImportForm()
    result = None
    if form.validate_on_submit():
        result = parse_rental_comp_csv(
            form.csv_file.data.stream,
            default_source_label=form.default_source_label.data,
            max_rows=current_app.config["RENT_COMP_MAX_IMPORT_ROWS"],
        )
        if not result.valid:
            flash("No rental comps were imported; correct the CSV errors below and try again.", "error")
        else:
            existing_fingerprints = set(
                db.session.execute(
                    db.select(RentalComparable.import_fingerprint).where(
                        RentalComparable.listing_id == listing.id,
                        RentalComparable.import_fingerprint.is_not(None),
                    )
                ).scalars()
            )
            records, skipped = insert_rental_comp_rows(
                listing, current_user.id, result, existing_fingerprints=existing_fingerprints
            )
            if records:
                db.session.add_all(records)
                db.session.commit()
            flash(
                f"Imported {len(records)} rental comparable{'s' if len(records) != 1 else ''}"
                + (f"; skipped {skipped} existing row{'s' if skipped != 1 else ''}." if skipped else "."),
                "success",
            )
            return redirect(url_for("listings.detail", listing_id=listing.id))
    elif not form.is_submitted():
        form.default_source_label.data = "MLS or broker CSV export"
    return render_template(
        "listings/rent_comp_import.html", listing=listing, form=form, import_result=result
    )


@bp.get("/<int:listing_id>/rent-comps/template.csv")
@login_required
def download_rent_comp_template(listing_id: int):
    """Download the parser-aligned CSV template only for an owned private listing."""
    _get_listing_or_404(listing_id)
    response = Response(RENT_COMP_CSV_TEMPLATE, mimetype="text/csv")
    response.headers["Content-Disposition"] = "attachment; filename=housing-intelligence-rental-comps.csv"
    response.headers["Cache-Control"] = "no-store, private"
    return response


@bp.post("/<int:listing_id>/rent-comps/<int:comparable_id>/delete")
@login_required
def delete_rent_comp(listing_id: int, comparable_id: int):
    listing = _get_listing_or_404(listing_id)
    comparable = _get_rent_comp_or_404(listing, comparable_id)
    db.session.delete(comparable)
    db.session.commit()
    flash("Rental comparable removed.", "success")
    return redirect(url_for("listings.detail", listing_id=listing.id))


@bp.post("/<int:listing_id>/rent-comps/apply-estimate")
@login_required
def apply_rent_comp_estimate(listing_id: int):
    listing = _get_listing_or_404(listing_id)
    form = RentCompApplyForm()
    if not form.validate_on_submit():
        flash("Could not apply the comparable-rent estimate.", "error")
        return redirect(url_for("listings.detail", listing_id=listing.id))
    summary = summarize_rent_comps(listing, criteria=criteria_from_policy(current_user.rent_comp_policy))
    if summary.suggested_monthly_rent is None:
        flash(summary.reason or "A supported rent estimate is not available yet.", "error")
    else:
        listing.estimated_monthly_rent = summary.suggested_monthly_rent
        db.session.commit()
        flash(
            f"Applied ${summary.suggested_monthly_rent:,.0f}/month from the median of "
            f"{summary.matched_count} recent matching rental comparables.",
            "success",
        )
    return redirect(url_for("listings.detail", listing_id=listing.id))


@bp.get("/<int:listing_id>/decisions/<int:decision_id>")
@login_required
def decision_detail(listing_id: int, decision_id: int):
    listing = _get_listing_or_404(listing_id)
    decision = db.session.get(ListingDecision, decision_id)
    if decision is None or decision.listing_id != listing.id or decision.user_id != current_user.id:
        abort(404)
    return render_template("listings/decision_detail.html", listing=listing, decision=decision)


@bp.get("/<int:listing_id>/decisions/<int:decision_id>/report")
@login_required
def decision_report(listing_id: int, decision_id: int):
    """Render an immutable, browser-printable report from one saved decision snapshot."""
    listing = _get_listing_or_404(listing_id)
    decision = db.session.get(ListingDecision, decision_id)
    if decision is None or decision.listing_id != listing.id or decision.user_id != current_user.id:
        abort(404)
    return render_template("listings/decision_report.html", decision=decision)


def _apply_form(form: ListingForm, listing: Listing) -> None:
    form.populate_obj(listing)
    listing.region_id = form.region_id_or_none()
    listing.client_matter_id = form.client_matter_id_or_none()


def _get_listing_or_404(listing_id: int) -> Listing:
    listing = db.session.get(Listing, listing_id)
    if listing is None or listing.user_id != current_user.id:
        abort(404)
    return listing


def _get_rent_comp_or_404(listing: Listing, comparable_id: int) -> RentalComparable:
    comparable = db.session.get(RentalComparable, comparable_id)
    if comparable is None or comparable.listing_id != listing.id or comparable.user_id != current_user.id:
        abort(404)
    return comparable


def _compare_listing_ids(values) -> list[int]:
    """Parse repeated or comma-separated IDs while preserving selection order."""
    ids: list[int] = []
    for raw_value in values.getlist("listing_ids"):
        for value in raw_value.split(","):
            try:
                listing_id = int(value)
            except ValueError:
                abort(400)
            if listing_id > 0 and listing_id not in ids:
                ids.append(listing_id)
    return ids


def _comparison_selection(listing_ids: list[int], buy_box_id: int | None):
    owned_listings = db.session.execute(
        db.select(Listing).where(Listing.user_id == current_user.id, Listing.id.in_(listing_ids))
    ).scalars().all()
    listings_by_id = {listing.id: listing for listing in owned_listings}
    if len(listings_by_id) != len(listing_ids):
        abort(404)
    listings = [listings_by_id[listing_id] for listing_id in listing_ids]
    buy_boxes = db.session.execute(
        db.select(BuyBox).where(BuyBox.user_id == current_user.id).order_by(BuyBox.updated_at.desc())
    ).scalars().all()
    buy_box = next((box for box in buy_boxes if box.id == buy_box_id), None) if buy_box_id else None
    if buy_box_id and buy_box is None:
        abort(404)
    return listings, buy_boxes, buy_box


def _optional_positive_int(value: str | None) -> int | None:
    if not value:
        return None
    try:
        parsed = int(value)
    except ValueError:
        abort(400)
    if parsed <= 0:
        abort(400)
    return parsed


def _get_comparison_record_or_404(comparison_id: int) -> ListingComparisonRecord:
    record = db.session.get(ListingComparisonRecord, comparison_id)
    if record is None or record.user_id != current_user.id:
        abort(404)
    return record

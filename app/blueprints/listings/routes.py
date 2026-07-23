"""CRUD for manually-tracked home listings (no MLS integration -- entered by hand)."""

from flask import abort, flash, redirect, render_template, url_for

from app.blueprints.listings import bp
from app.blueprints.listings.forms import ListingForm
from app.extensions import db
from app.models import Listing


@bp.route("/")
def index():
    listings = db.session.execute(db.select(Listing).order_by(Listing.created_at.desc())).scalars().all()
    return render_template("listings/index.html", listings=listings)


@bp.route("/new", methods=["GET", "POST"])
def new():
    form = ListingForm()
    if form.validate_on_submit():
        listing = Listing()
        _apply_form(form, listing)
        db.session.add(listing)
        db.session.commit()
        flash(f"Added listing at {listing.full_address}.", "success")
        return redirect(url_for("listings.detail", listing_id=listing.id))
    return render_template("listings/form.html", form=form, listing=None)


@bp.route("/<int:listing_id>")
def detail(listing_id: int):
    listing = db.session.get(Listing, listing_id)
    if listing is None:
        abort(404)
    return render_template("listings/detail.html", listing=listing)


@bp.route("/<int:listing_id>/edit", methods=["GET", "POST"])
def edit(listing_id: int):
    listing = db.session.get(Listing, listing_id)
    if listing is None:
        abort(404)

    form = ListingForm(obj=listing)
    if form.validate_on_submit():
        _apply_form(form, listing)
        db.session.commit()
        flash("Listing updated.", "success")
        return redirect(url_for("listings.detail", listing_id=listing.id))
    return render_template("listings/form.html", form=form, listing=listing)


@bp.route("/<int:listing_id>/delete", methods=["POST"])
def delete(listing_id: int):
    listing = db.session.get(Listing, listing_id)
    if listing is None:
        abort(404)
    db.session.delete(listing)
    db.session.commit()
    flash("Listing deleted.", "success")
    return redirect(url_for("listings.index"))


def _apply_form(form: ListingForm, listing: Listing) -> None:
    form.populate_obj(listing)
    listing.region_id = form.region_id_or_none()

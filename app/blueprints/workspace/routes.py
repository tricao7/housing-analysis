from datetime import date, datetime

from flask import Response, abort, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required, logout_user
from sqlalchemy.exc import IntegrityError

from app.blueprints.workspace import bp
from app.blueprints.workspace.forms import (
    BuyBoxForm,
    ActionItemForm,
    ActionItemMutationForm,
    ClientMatterForm,
    DeleteAccountForm,
    RentCompPolicyForm,
    SavedAreaForm,
)
from app.extensions import db
from app.models import (
    AreaSnapshot,
    ActionItem,
    ActionItemPriority,
    ActionItemStatus,
    BuyBox,
    ClientMatter,
    ClientMatterStage,
    Listing,
    Region,
    RentCompPolicy,
    SavedArea,
    SavedAreaStatus,
)
from app.services.area_briefs import BriefConfigurationError, create_brief
from app.services.action_items import (
    filter_action_items,
    parse_action_item_filters,
    queue_summary,
    sort_closed_action_items,
    sort_open_action_items,
)
from app.services.calendar_export import action_items_to_icalendar
from app.services.review_queue import build_review_queue
from app.services.workspace_export import export_workspace, to_json_safe


@bp.post("/areas/<int:region_id>/save")
@login_required
def save_area(region_id: int):
    region = db.session.get(Region, region_id)
    if region is None:
        abort(404)
    form = SavedAreaForm()
    if not form.validate_on_submit():
        flash("Could not save this area. Please check the form fields.", "error")
        return redirect(url_for("markets.region_detail", region_id=region_id))
    saved = db.session.scalar(db.select(SavedArea).where(SavedArea.user_id == current_user.id, SavedArea.region_id == region_id))
    if saved is None:
        saved = SavedArea(user_id=current_user.id, region_id=region_id)
        db.session.add(saved)
    saved.status = SavedAreaStatus(form.status.data)
    saved.notes = form.notes.data.strip() if form.notes.data else None
    saved.last_reviewed_at = datetime.utcnow()
    db.session.commit()
    flash(f"{region.name} is in your workspace.", "success")
    return redirect(url_for("markets.region_detail", region_id=region_id))


@bp.post("/areas/<int:region_id>/remove")
@login_required
def remove_area(region_id: int):
    saved = db.session.scalar(db.select(SavedArea).where(SavedArea.user_id == current_user.id, SavedArea.region_id == region_id))
    if saved is None:
        abort(404)
    db.session.delete(saved)
    db.session.commit()
    flash("Area removed from your workspace.", "success")
    return redirect(request.referrer or url_for("dashboard.index"))


@bp.post("/snapshots/<int:snapshot_id>/brief")
@login_required
def generate_brief(snapshot_id: int):
    snapshot = db.session.get(AreaSnapshot, snapshot_id)
    if snapshot is None:
        abort(404)
    try:
        create_brief(current_user, snapshot)
    except BriefConfigurationError as error:
        flash(str(error), "error")
    except Exception:
        flash("The area brief could not be generated. Your saved evidence is unchanged.", "error")
    else:
        flash("Area brief created from this snapshot's dated evidence.", "success")
    return redirect(url_for("markets.region_detail", region_id=snapshot.region_id))


@bp.route("/buy-boxes")
@login_required
def buy_boxes():
    boxes = db.session.execute(
        db.select(BuyBox).where(BuyBox.user_id == current_user.id).order_by(BuyBox.updated_at.desc())
    ).scalars().all()
    return render_template("workspace/buy_boxes.html", boxes=boxes)


@bp.route("/buy-boxes/new", methods=["GET", "POST"])
@login_required
def new_buy_box():
    form = BuyBoxForm()
    if form.validate_on_submit():
        box = BuyBox(user_id=current_user.id)
        _apply_buy_box_form(form, box)
        db.session.add(box)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            form.name.errors.append("You already have a buy box with that name.")
        else:
            flash("Buy box created. Listings will now show a conservative fit check.", "success")
            return redirect(url_for("workspace.buy_boxes"))
    return render_template("workspace/buy_box_form.html", form=form, box=None)


@bp.route("/buy-boxes/<int:buy_box_id>/edit", methods=["GET", "POST"])
@login_required
def edit_buy_box(buy_box_id: int):
    box = _get_buy_box_or_404(buy_box_id)
    form = BuyBoxForm(obj=box)
    if request.method == "GET":
        form.property_types.data = ", ".join(box.property_types or [])
    if form.validate_on_submit():
        _apply_buy_box_form(form, box)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            form.name.errors.append("You already have a buy box with that name.")
        else:
            flash("Buy box updated.", "success")
            return redirect(url_for("workspace.buy_boxes"))
    return render_template("workspace/buy_box_form.html", form=form, box=box)


@bp.post("/buy-boxes/<int:buy_box_id>/delete")
@login_required
def delete_buy_box(buy_box_id: int):
    box = _get_buy_box_or_404(buy_box_id)
    db.session.delete(box)
    db.session.commit()
    flash("Buy box deleted.", "success")
    return redirect(url_for("workspace.buy_boxes"))


@bp.get("/clients")
@login_required
def clients():
    matters = db.session.execute(
        db.select(ClientMatter)
        .where(ClientMatter.user_id == current_user.id)
        .order_by(ClientMatter.updated_at.desc(), ClientMatter.display_name)
    ).scalars().all()
    return render_template("workspace/clients.html", matters=matters)


@bp.route("/clients/new", methods=["GET", "POST"])
@login_required
def new_client():
    form = ClientMatterForm()
    if form.validate_on_submit():
        matter = ClientMatter(user_id=current_user.id)
        _apply_client_form(form, matter)
        db.session.add(matter)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            form.display_name.errors.append("You already have a client matter with that label.")
        else:
            flash("Client matter created. You can now attach listings to it.", "success")
            return redirect(url_for("workspace.client_detail", client_id=matter.id))
    return render_template("workspace/client_form.html", form=form, matter=None)


@bp.route("/clients/<int:client_id>", methods=["GET", "POST"])
@login_required
def client_detail(client_id: int):
    matter = _get_client_or_404(client_id)
    form = ClientMatterForm(obj=matter)
    if request.method == "GET":
        form.stage.data = matter.stage.value
    if form.validate_on_submit():
        _apply_client_form(form, matter)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            form.display_name.errors.append("You already have a client matter with that label.")
        else:
            flash("Client matter updated.", "success")
            return redirect(url_for("workspace.client_detail", client_id=matter.id))
    return render_template("workspace/client_detail.html", matter=matter, form=form)


@bp.post("/clients/<int:client_id>/delete")
@login_required
def delete_client(client_id: int):
    matter = _get_client_or_404(client_id)
    # Preserve property research when a matter is removed; only the private association is cleared.
    for listing in matter.listings:
        listing.client_matter = None
    for action_item in matter.action_items:
        action_item.client_matter = None
    db.session.delete(matter)
    db.session.commit()
    flash("Client matter removed. Linked listings remain in your workspace.", "success")
    return redirect(url_for("workspace.clients"))


@bp.get("/tasks")
@login_required
def tasks():
    today = date.today()
    matters = db.session.execute(
        db.select(ClientMatter)
        .where(ClientMatter.user_id == current_user.id)
        .order_by(ClientMatter.display_name)
    ).scalars().all()
    listings = db.session.execute(
        db.select(Listing)
        .where(Listing.user_id == current_user.id)
        .order_by(Listing.created_at.desc())
    ).scalars().all()
    action_items = db.session.execute(
        db.select(ActionItem).where(ActionItem.user_id == current_user.id)
    ).scalars().all()
    filters = parse_action_item_filters(
        request.args,
        client_matter_ids=(matter.id for matter in matters),
        listing_ids=(listing.id for listing in listings),
    )
    filtered_items = filter_action_items(action_items, filters, today=today)
    open_items = sort_open_action_items(item for item in filtered_items if item.status == ActionItemStatus.OPEN)
    closed_items = sort_closed_action_items(item for item in filtered_items if item.status != ActionItemStatus.OPEN)
    return render_template(
        "workspace/tasks.html",
        open_items=open_items,
        closed_items=closed_items,
        matters=matters,
        listings=listings,
        task_filters=filters,
        queue_summary=queue_summary(action_items, today=today),
        today=today,
    )


@bp.get("/tasks/calendar.ics")
@login_required
def export_tasks_calendar():
    """Download the current user's open, all-day follow-ups as a private iCalendar file."""
    open_items = db.session.execute(
        db.select(ActionItem)
        .where(ActionItem.user_id == current_user.id, ActionItem.status == ActionItemStatus.OPEN)
        .order_by(ActionItem.due_on, ActionItem.created_at)
    ).scalars().all()
    response = Response(action_items_to_icalendar(open_items), mimetype="text/calendar")
    response.headers["Content-Disposition"] = "attachment; filename=housing-intelligence-action-items.ics"
    response.headers["Cache-Control"] = "no-store, private"
    return response


@bp.route("/tasks/new", methods=["GET", "POST"])
@login_required
def new_task():
    form = ActionItemForm(current_user.id)
    if form.validate_on_submit():
        item = ActionItem(user_id=current_user.id)
        _apply_action_item_form(form, item)
        db.session.add(item)
        db.session.commit()
        flash("Action item created.", "success")
        return redirect(url_for("workspace.tasks"))
    if not form.is_submitted():
        _prefill_action_item_context(form)
        form.due_on.data = date.today()
    return render_template("workspace/task_form.html", form=form, action_item=None)


@bp.route("/tasks/<int:action_item_id>", methods=["GET", "POST"])
@login_required
def task_detail(action_item_id: int):
    item = _get_action_item_or_404(action_item_id)
    form = ActionItemForm(current_user.id, obj=item)
    if request.method == "GET":
        form.client_matter_id.data = item.client_matter_id or 0
        form.listing_id.data = item.listing_id or 0
        form.status.data = item.status.value
        form.priority.data = item.priority.value
    if form.validate_on_submit():
        _apply_action_item_form(form, item)
        db.session.commit()
        flash("Action item updated.", "success")
        return redirect(url_for("workspace.task_detail", action_item_id=item.id))
    return render_template("workspace/task_form.html", form=form, action_item=item)


@bp.post("/tasks/<int:action_item_id>/complete")
@login_required
def complete_task(action_item_id: int):
    item = _get_action_item_or_404(action_item_id)
    form = ActionItemMutationForm()
    if not form.validate_on_submit():
        abort(400)
    item.status = ActionItemStatus.COMPLETED
    item.completed_at = datetime.utcnow()
    db.session.commit()
    flash("Action item completed.", "success")
    return redirect(request.referrer or url_for("workspace.tasks"))


@bp.post("/tasks/<int:action_item_id>/reopen")
@login_required
def reopen_task(action_item_id: int):
    item = _get_action_item_or_404(action_item_id)
    form = ActionItemMutationForm()
    if not form.validate_on_submit():
        abort(400)
    item.status = ActionItemStatus.OPEN
    item.completed_at = None
    db.session.commit()
    flash("Action item reopened.", "success")
    return redirect(request.referrer or url_for("workspace.tasks"))


@bp.post("/tasks/<int:action_item_id>/delete")
@login_required
def delete_task(action_item_id: int):
    item = _get_action_item_or_404(action_item_id)
    form = ActionItemMutationForm()
    if not form.validate_on_submit():
        abort(400)
    db.session.delete(item)
    db.session.commit()
    flash("Action item deleted.", "success")
    return redirect(url_for("workspace.tasks"))


@bp.get("/review")
@login_required
def review_queue():
    queue = build_review_queue(
        current_user,
        area_days=current_app.config["AREA_REVIEW_DAYS"],
        listing_days=current_app.config["LISTING_REVIEW_DAYS"],
    )
    return render_template("workspace/review.html", queue=queue)


@bp.post("/areas/<int:region_id>/review")
@login_required
def mark_area_reviewed(region_id: int):
    saved = db.session.scalar(
        db.select(SavedArea).where(SavedArea.user_id == current_user.id, SavedArea.region_id == region_id)
    )
    if saved is None:
        abort(404)
    saved.last_reviewed_at = datetime.utcnow()
    db.session.commit()
    flash(f"{saved.region.name} marked as reviewed.", "success")
    return redirect(url_for("workspace.review_queue"))


@bp.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    policy = current_user.rent_comp_policy
    policy_form = RentCompPolicyForm(obj=policy) if policy else RentCompPolicyForm()
    if policy_form.validate_on_submit():
        if policy is None:
            policy = RentCompPolicy(user_id=current_user.id)
            db.session.add(policy)
        policy_form.populate_obj(policy)
        db.session.commit()
        flash("Rental-comparable standards saved. Future decisions will capture these exact settings.", "success")
        return redirect(url_for("workspace.settings"))
    return render_template(
        "workspace/settings.html",
        delete_account_form=DeleteAccountForm(),
        rent_comp_policy_form=policy_form,
        rent_comp_policy=policy,
    )


@bp.get("/export.json")
@login_required
def export_json():
    payload = to_json_safe(export_workspace(current_user))
    response = jsonify(payload)
    response.headers["Content-Disposition"] = "attachment; filename=housing-intelligence-workspace.json"
    response.headers["Cache-Control"] = "no-store, private"
    return response


@bp.post("/account/delete")
@login_required
def delete_account():
    form = DeleteAccountForm()
    if not form.validate_on_submit():
        flash("Account deletion was not confirmed.", "error")
        return redirect(url_for("workspace.settings"))
    if current_user.password_hash and not current_user.check_password(form.current_password.data or ""):
        flash("Current password is incorrect. Your workspace was not deleted.", "error")
        return redirect(url_for("workspace.settings"))
    user = current_user._get_current_object()
    logout_user()
    db.session.delete(user)
    db.session.commit()
    flash("Your account and private workspace data were permanently deleted.", "success")
    return redirect(url_for("auth.register"))


def _get_buy_box_or_404(buy_box_id: int) -> BuyBox:
    box = db.session.get(BuyBox, buy_box_id)
    if box is None or box.user_id != current_user.id:
        abort(404)
    return box


def _get_client_or_404(client_id: int) -> ClientMatter:
    matter = db.session.get(ClientMatter, client_id)
    if matter is None or matter.user_id != current_user.id:
        abort(404)
    return matter


def _get_action_item_or_404(action_item_id: int) -> ActionItem:
    item = db.session.get(ActionItem, action_item_id)
    if item is None or item.user_id != current_user.id:
        abort(404)
    return item


def _apply_buy_box_form(form: BuyBoxForm, box: BuyBox) -> None:
    form.populate_obj(box)
    box.name = form.name.data.strip()
    box.target_state = form.target_state.data.strip().upper() if form.target_state.data else None
    box.target_city = form.target_city.data.strip() if form.target_city.data else None
    box.property_types = form.property_type_values()


def _apply_client_form(form: ClientMatterForm, matter: ClientMatter) -> None:
    matter.display_name = form.display_name.data.strip()
    matter.stage = ClientMatterStage(form.stage.data)
    matter.notes = form.notes.data.strip() if form.notes.data else None


def _apply_action_item_form(form: ActionItemForm, item: ActionItem) -> None:
    item.title = form.title.data.strip()
    item.due_on = form.due_on.data
    item.priority = ActionItemPriority(form.priority.data)
    item.status = ActionItemStatus(form.status.data)
    item.client_matter_id = form.client_matter_id_or_none()
    item.listing_id = form.listing_id_or_none()
    item.notes = form.notes.data.strip() if form.notes.data else None
    item.completed_at = datetime.utcnow() if item.status == ActionItemStatus.COMPLETED else None


def _prefill_action_item_context(form: ActionItemForm) -> None:
    """Use owned query-string context as a convenience without trusting it for mutation."""
    for parameter, getter, field in (
        ("client_id", _get_client_or_404, form.client_matter_id),
        ("listing_id", _get_listing_for_action_or_404, form.listing_id),
    ):
        raw_id = request.args.get(parameter, type=int)
        if raw_id:
            field.data = getter(raw_id).id


def _get_listing_for_action_or_404(listing_id: int):
    from app.models import Listing

    listing = db.session.get(Listing, listing_id)
    if listing is None or listing.user_id != current_user.id:
        abort(404)
    return listing

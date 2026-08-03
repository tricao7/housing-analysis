"""Landing page: a private agent command center and market-selection workspace."""

from datetime import date

from sqlalchemy import func
from flask_login import current_user, login_required

from app.blueprints.dashboard import bp
from app.extensions import db
from app.models import (
    ActionItem,
    ActionItemStatus,
    BuyBox,
    ClientMatter,
    ClientMatterStage,
    DataSourceCoverage,
    DataRefreshRun,
    Listing,
    MarketFactor,
    Region,
    RegionLevel,
    SavedArea,
)
from app.services.area_intelligence import current_snapshots
from app.services.data_readiness import summarize_data_readiness
from app.services.review_queue import build_review_queue
from flask import render_template, url_for


@bp.route("/")
@login_required
def index():
    region_counts = dict(
        db.session.execute(
            db.select(Region.region_level, func.count(Region.id)).group_by(Region.region_level)
        ).all()
    )

    latest_zhvi_date = db.session.execute(
        db.select(func.max(MarketFactor.as_of_date)).where(MarketFactor.series_code == "ZHVI")
    ).scalar()

    listing_count = db.session.scalar(db.select(func.count(Listing.id)).where(Listing.user_id == current_user.id))
    active_client_count = db.session.scalar(
        db.select(func.count(ClientMatter.id)).where(
            ClientMatter.user_id == current_user.id,
            ClientMatter.stage == ClientMatterStage.ACTIVE,
        )
    )
    today = date.today()
    upcoming_actions = db.session.execute(
        db.select(ActionItem)
        .where(ActionItem.user_id == current_user.id, ActionItem.status == ActionItemStatus.OPEN)
        .order_by(ActionItem.due_on, ActionItem.created_at)
        .limit(5)
    ).scalars().all()
    open_action_count = db.session.scalar(
        db.select(func.count(ActionItem.id)).where(
            ActionItem.user_id == current_user.id,
            ActionItem.status == ActionItemStatus.OPEN,
        )
    )
    overdue_action_count = db.session.scalar(
        db.select(func.count(ActionItem.id)).where(
            ActionItem.user_id == current_user.id,
            ActionItem.status == ActionItemStatus.OPEN,
            ActionItem.due_on < today,
        )
    )
    snapshots = current_snapshots((RegionLevel.METRO,))[:12]
    saved_areas = db.session.execute(
        db.select(SavedArea).where(SavedArea.user_id == current_user.id).order_by(SavedArea.updated_at.desc())
    ).scalars().all()
    buy_box_count = db.session.scalar(
        db.select(func.count(BuyBox.id)).where(BuyBox.user_id == current_user.id)
    )
    latest_refresh = db.session.scalar(
        db.select(DataRefreshRun).order_by(DataRefreshRun.started_at.desc())
    )
    review_queue = build_review_queue(current_user)
    coverage_records = db.session.execute(db.select(DataSourceCoverage)).scalars().all()
    data_readiness = summarize_data_readiness(coverage_records)
    onboarding_steps = (
        {
            "complete": bool(buy_box_count),
            "title": "Define your acquisition criteria",
            "detail": "Set repeatable property, financing, and cash-flow thresholds.",
            "url": url_for("workspace.new_buy_box"),
            "action": "Create criteria",
        },
        {
            "complete": bool(saved_areas),
            "title": "Save a market to research",
            "detail": "Compare dated public evidence, then retain a private thesis and status.",
            "url": url_for("markets.index"),
            "action": "Explore markets",
        },
        {
            "complete": bool(active_client_count),
            "title": "Create a client matter",
            "detail": "Keep property research and follow-ups private and connected to the right case.",
            "url": url_for("workspace.new_client"),
            "action": "Add client matter",
        },
        {
            "complete": bool(listing_count),
            "title": "Underwrite a first property",
            "detail": "Add dated rental evidence, stress the assumptions, and save a decision record.",
            "url": url_for("listings.new"),
            "action": "Add property",
        },
    )

    return render_template(
        "dashboard/index.html",
        region_counts=region_counts,
        region_levels=RegionLevel,
        latest_zhvi_date=latest_zhvi_date,
        listing_count=listing_count,
        active_client_count=active_client_count,
        upcoming_actions=upcoming_actions,
        open_action_count=open_action_count,
        overdue_action_count=overdue_action_count,
        today=today,
        snapshots=snapshots,
        saved_areas=saved_areas,
        latest_refresh=latest_refresh,
        review_count=review_queue.count,
        data_readiness=data_readiness,
        onboarding_steps=onboarding_steps,
    )

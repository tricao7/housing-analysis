"""Displays the ML model's investment-appreciation score for regions.

Scores are precomputed by `flask score-regions` (see app/services/scoring.py) and simply
read here -- nothing is computed on page load.
"""

from flask import abort, render_template, request
from flask_login import login_required
from sqlalchemy import func, select

from app.blueprints.investment import bp
from app.extensions import db
from app.models import InvestmentScore, Region, RegionLevel


def _latest_score_subquery():
    """One row per region: its most recent InvestmentScore, regardless of model_version."""
    ranked = select(
        InvestmentScore,
        func.row_number()
        .over(
            partition_by=InvestmentScore.region_id,
            order_by=InvestmentScore.as_of_date.desc(),
        )
        .label("rn"),
    ).subquery()
    return select(ranked).where(ranked.c.rn == 1)


@bp.route("/")
@login_required
def index():
    level_filter = request.args.get("level")
    search = request.args.get("q", "").strip()

    subq = _latest_score_subquery().subquery()
    query = (
        select(subq, Region)
        .join(Region, Region.id == subq.c.region_id)
        .order_by(subq.c.score.desc())
    )
    if level_filter and level_filter in RegionLevel._value2member_map_:
        query = query.where(Region.region_level == RegionLevel(level_filter))
    if search:
        query = query.where(Region.name.ilike(f"%{search}%"))

    rows = db.session.execute(query).all()
    return render_template(
        "investment/index.html",
        rows=rows,
        region_levels=RegionLevel,
        level_filter=level_filter,
        search=search,
    )


@bp.route("/region/<int:region_id>")
@login_required
def region_score(region_id: int):
    region = db.session.get(Region, region_id)
    if region is None:
        abort(404)

    history = (
        db.session.execute(
            select(InvestmentScore)
            .where(InvestmentScore.region_id == region_id)
            .order_by(InvestmentScore.as_of_date.desc())
        )
        .scalars()
        .all()
    )

    latest = history[0] if history else None

    return render_template(
        "investment/region_score.html",
        region=region,
        latest=latest,
        history=history,
    )

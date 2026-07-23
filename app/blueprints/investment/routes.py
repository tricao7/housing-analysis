"""Displays the ML model's investment-appreciation score for regions.

Scores are precomputed by `flask score-regions` (see app/services/scoring.py) and simply
read here -- nothing is computed on page load.
"""

from flask import abort, render_template
from sqlalchemy import func, select

from app.blueprints.investment import bp
from app.extensions import db
from app.models import InvestmentScore, Region


def _latest_score_subquery():
    """One row per region: its most recent InvestmentScore, regardless of model_version."""
    ranked = select(
        InvestmentScore,
        func.row_number()
        .over(partition_by=InvestmentScore.region_id, order_by=InvestmentScore.as_of_date.desc())
        .label("rn"),
    ).subquery()
    return select(ranked).where(ranked.c.rn == 1)


@bp.route("/")
def index():
    subq = _latest_score_subquery().subquery()
    rows = db.session.execute(
        select(subq, Region)
        .join(Region, Region.id == subq.c.region_id)
        .order_by(subq.c.score.desc())
    ).all()
    return render_template("investment/index.html", rows=rows)


@bp.route("/region/<int:region_id>")
def region_score(region_id: int):
    region = db.session.get(Region, region_id)
    if region is None:
        abort(404)

    history = db.session.execute(
        select(InvestmentScore)
        .where(InvestmentScore.region_id == region_id)
        .order_by(InvestmentScore.as_of_date.desc())
    ).scalars().all()

    latest = history[0] if history else None

    return render_template(
        "investment/region_score.html",
        region=region,
        latest=latest,
        history=history,
    )

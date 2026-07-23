"""Landing page: a quick-glance summary of what's in the database."""

from sqlalchemy import func

from app.blueprints.dashboard import bp
from app.extensions import db
from app.models import InvestmentScore, Listing, MarketFactor, Region, RegionLevel
from flask import render_template


@bp.route("/")
def index():
    region_counts = dict(
        db.session.execute(
            db.select(Region.region_level, func.count(Region.id)).group_by(Region.region_level)
        ).all()
    )

    latest_zhvi_date = db.session.execute(
        db.select(func.max(MarketFactor.as_of_date)).where(MarketFactor.series_code == "ZHVI")
    ).scalar()

    listing_count = db.session.scalar(db.select(func.count(Listing.id)))

    top_scores = db.session.execute(
        db.select(InvestmentScore, Region)
        .join(Region, InvestmentScore.region_id == Region.id)
        .order_by(InvestmentScore.score.desc())
        .limit(5)
    ).all()

    return render_template(
        "dashboard/index.html",
        region_counts=region_counts,
        region_levels=RegionLevel,
        latest_zhvi_date=latest_zhvi_date,
        listing_count=listing_count,
        top_scores=top_scores,
    )

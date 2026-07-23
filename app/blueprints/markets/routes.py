"""Browse regions and inspect the raw economic/market factor time series behind them."""

from flask import abort, render_template, request

from app.blueprints.markets import bp
from app.extensions import db
from app.models import MarketFactor, Region, RegionLevel


@bp.route("/")
def index():
    level_filter = request.args.get("level")
    search = request.args.get("q", "").strip()

    query = db.select(Region).order_by(Region.size_rank.asc().nulls_last())
    if level_filter and level_filter in RegionLevel._value2member_map_:
        query = query.where(Region.region_level == RegionLevel(level_filter))
    if search:
        query = query.where(Region.name.ilike(f"%{search}%"))

    regions = db.session.execute(query.limit(100)).scalars().all()

    return render_template(
        "markets/index.html",
        regions=regions,
        region_levels=RegionLevel,
        level_filter=level_filter,
        search=search,
    )


@bp.route("/<int:region_id>")
def region_detail(region_id: int):
    region = db.session.get(Region, region_id)
    if region is None:
        abort(404)

    factors = db.session.execute(
        db.select(MarketFactor)
        .where(MarketFactor.region_id == region_id)
        .order_by(MarketFactor.source, MarketFactor.series_code, MarketFactor.as_of_date)
    ).scalars().all()

    # Group into {"source:series_code": [(date, value), ...]} so the template can render one
    # chart per indicator without re-querying per series. String keys (not tuples) because
    # this dict gets serialized to JSON for Chart.js via the `tojson` filter.
    series_by_key: dict[str, list[tuple[str, float]]] = {}
    for f in factors:
        key = f"{f.source.value}:{f.series_code}"
        series_by_key.setdefault(key, []).append((f.as_of_date.isoformat(), f.value))

    latest_zhvi = None
    zhvi_series = series_by_key.get("zillow:ZHVI")
    if zhvi_series:
        latest_zhvi = zhvi_series[-1][1]

    return render_template(
        "markets/region_detail.html",
        region=region,
        series_by_key=series_by_key,
        latest_zhvi=latest_zhvi,
    )

"""Browse regions and inspect the raw economic/market factor time series behind them."""

from flask import abort, render_template, request
from flask_login import current_user, login_required

from app.blueprints.markets import bp
from app.extensions import db
from app.blueprints.workspace.forms import SavedAreaForm
from app.models import AreaBrief, DataSourceCoverage, MarketFactor, Region, RegionLevel, SavedArea
from app.services.area_intelligence import build_snapshot
from app.services.data_sources.provenance import seed_expected_sources


@bp.route("/")
@login_required
def index():
    level_filter = request.args.get("level")
    search = request.args.get("q", "").strip()

    query = db.select(Region).order_by(Region.size_rank.asc().nulls_last())
    if level_filter and level_filter in RegionLevel._value2member_map_:
        query = query.where(Region.region_level == RegionLevel(level_filter))
    if search:
        query = query.where(Region.name.ilike(f"%{search}%"))

    regions = db.session.execute(query.limit(100)).scalars().all()
    snapshot_by_region = {
        region.id: snapshot for region in regions if (snapshot := build_snapshot(region))
    }

    return render_template(
        "markets/index.html",
        regions=regions,
        region_levels=RegionLevel,
        level_filter=level_filter,
        search=search,
        snapshot_by_region=snapshot_by_region,
    )


@bp.get("/compare")
@login_required
def compare():
    """Compare up to four like-for-like markets without concealing absent scorecards."""
    raw_ids = request.args.getlist("region_id")
    try:
        region_ids = list(dict.fromkeys(int(value) for value in raw_ids))
    except ValueError:
        abort(400, "Market selections must be valid numeric identifiers.")
    if not 2 <= len(region_ids) <= 4:
        abort(400, "Select between two and four markets to compare.")
    regions_by_id = {
        region.id: region
        for region in db.session.execute(db.select(Region).where(Region.id.in_(region_ids))).scalars()
    }
    if len(regions_by_id) != len(region_ids):
        abort(404)
    regions = [regions_by_id[region_id] for region_id in region_ids]
    levels = {region.region_level for region in regions}
    if len(levels) != 1:
        abort(400, "Compare markets at one geography level at a time (for example, metros only).")
    comparisons = []
    for region in regions:
        snapshot = build_snapshot(region)
        comparisons.append(
            {
                "region": region,
                "snapshot": snapshot,
                "evidence": snapshot.evidence[:5] if snapshot else [],
            }
        )
    return render_template("markets/compare.html", comparisons=comparisons, region_level=regions[0].region_level)


@bp.route("/<int:region_id>")
@login_required
def region_detail(region_id: int):
    region = db.session.get(Region, region_id)
    if region is None:
        abort(404)
    seed_expected_sources()

    factors = (
        db.session.execute(
            db.select(MarketFactor)
            .where(MarketFactor.region_id == region_id)
            .order_by(
                MarketFactor.source, MarketFactor.series_code, MarketFactor.as_of_date
            )
        )
        .scalars()
        .all()
    )

    # Group into {"source:series_code": [(date, value), ...]} so the template can render one
    # chart per indicator without re-querying per series. String keys (not tuples) because
    # this dict gets serialized to JSON for Chart.js via the `tojson` filter.
    series_by_key: dict[str, list[tuple[str, float]]] = {}
    series_units: dict[str, str | None] = {}
    for f in factors:
        key = f"{f.source.value}:{f.series_code}"
        series_by_key.setdefault(key, []).append((f.as_of_date.isoformat(), f.value))
        series_units.setdefault(key, f.unit)

    latest_zhvi = None
    zhvi_series = series_by_key.get("zillow:ZHVI")
    if zhvi_series:
        latest_zhvi = zhvi_series[-1][1]

    snapshot = build_snapshot(region)
    saved_area = db.session.scalar(db.select(SavedArea).where(SavedArea.user_id == current_user.id, SavedArea.region_id == region.id))
    form = SavedAreaForm(obj=saved_area)
    if not saved_area:
        form.status.data = "researching"
    briefs = []
    if snapshot:
        briefs = db.session.execute(db.select(AreaBrief).where(AreaBrief.user_id == current_user.id, AreaBrief.snapshot_id == snapshot.id).order_by(AreaBrief.created_at.desc())).scalars().all()
    child_regions = db.session.execute(
        db.select(Region)
        .where(Region.parent_region_id == region.id)
        .order_by(Region.size_rank.asc().nulls_last(), Region.name)
        .limit(100)
    ).scalars().all()
    signal_labels = {
        "BPS_PERMITS_TOTAL": "Supply pipeline",
        "BLS_UNEMPLOYMENT_RATE": "Local unemployment",
        "BLS_EMPLOYMENT": "Local employment",
        "FHFA_HPI": "FHFA price index",
        "HUD_FMR_2BR": "HUD 2BR rent benchmark",
        "HMDA_APPLICATIONS": "Mortgage applications",
        "HMDA_DENIAL_RATE": "Mortgage denial rate",
        "FEMA_RISK_SCORE": "FEMA hazard risk",
    }
    latest_signals = {}
    for factor in factors:
        if factor.series_code in signal_labels:
            latest_signals[factor.series_code] = factor
    professional_signals = [
        {"label": signal_labels[code], "factor": factor}
        for code, factor in latest_signals.items()
    ]
    professional_coverage = db.session.execute(
        db.select(DataSourceCoverage)
        .where(DataSourceCoverage.source.in_(["bps", "bls", "fhfa", "hud", "hmda", "fema"]))
        .order_by(DataSourceCoverage.source)
    ).scalars().all()
    return render_template(
        "markets/region_detail.html",
        region=region,
        series_by_key=series_by_key,
        series_units=series_units,
        latest_zhvi=latest_zhvi,
        snapshot=snapshot,
        saved_area=saved_area,
        saved_area_form=form,
        briefs=briefs,
        child_regions=child_regions,
        professional_signals=professional_signals,
        professional_coverage=professional_coverage,
    )

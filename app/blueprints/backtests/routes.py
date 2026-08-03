"""View and run appreciation-model walk-forward validation."""

from flask import current_app, flash, redirect, render_template, url_for
from flask_login import login_required

from app.blueprints.backtests import bp
from app.extensions import db
from app.ml import model_registry
from app.models import AppreciationBacktestResult, AppreciationBacktestRun, Region


@bp.get("/")
@login_required
def index():
    run = db.session.scalar(
        db.select(AppreciationBacktestRun).order_by(AppreciationBacktestRun.created_at.desc())
    )
    results = []
    if run:
        results = db.session.execute(
            db.select(AppreciationBacktestResult, Region)
            .join(Region, Region.id == AppreciationBacktestResult.region_id)
            .where(AppreciationBacktestResult.run_id == run.id)
            .order_by(AppreciationBacktestResult.absolute_error.desc())
            .limit(25)
        ).all()
    validation = None
    try:
        artifact = model_registry.load(current_app.config["MODEL_ARTIFACT_PATH"])
    except RuntimeError:
        pass
    else:
        validation = artifact.get("validation")
        if validation:
            validation = {**validation, "model_version": artifact["model_version"]}
    return render_template(
        "backtests/index.html",
        run=run,
        results=results,
        validation=validation,
        deployable=bool(run and run.mae < run.baseline_mae),
    )


@bp.post("/run")
@login_required
def run():
    from app.services.backtesting import run_walk_forward_backtest

    try:
        report = run_walk_forward_backtest()
    except RuntimeError as error:
        flash(str(error), "error")
    else:
        flash(f"Backtest #{report.id} completed across {report.sample_count:,} historical forecasts.", "success")
    return redirect(url_for("backtests.index"))

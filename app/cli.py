"""Custom `flask` CLI commands. Registered on the app in app/__init__.py.

Ingestion has a strict order, since later steps depend on Region rows the earlier ones
create: ingest-zillow -> ingest-fred -> ingest-census -> train-model -> score-regions.
"""

from datetime import date, timedelta
from decimal import Decimal
import json

import click
from email_validator import EmailNotValidError, validate_email
import time
from flask import current_app


def register(app) -> None:
    app.cli.add_command(ingest_zillow)
    app.cli.add_command(ingest_fred)
    app.cli.add_command(ingest_census)
    app.cli.add_command(ingest_professional_data)
    app.cli.add_command(train_model)
    app.cli.add_command(score_regions)
    app.cli.add_command(claim_legacy_data)
    app.cli.add_command(refresh_market_data)
    app.cli.add_command(run_refresh_scheduler)
    app.cli.add_command(refresh_area_snapshots)
    app.cli.add_command(reconcile_zillow_geography)
    app.cli.add_command(backtest_appreciation)
    app.cli.add_command(create_demo_workspace)
    app.cli.add_command(doctor)


@click.command("doctor")
@click.option("--json", "json_output", is_flag=True, help="Print machine-readable diagnostics without secrets.")
@click.option("--strict", is_flag=True, help="Exit non-zero when any warning or failure is found.")
def doctor(json_output: bool, strict: bool) -> None:
    """Check self-hosted setup, database schema, local data folders, and optional integrations."""
    from app.services.diagnostics import collect_diagnostics, diagnostics_as_dicts

    diagnostics = collect_diagnostics(current_app)
    if json_output:
        click.echo(json.dumps(diagnostics_as_dicts(diagnostics), indent=2))
    else:
        symbols = {"pass": "OK", "warn": "WARN", "fail": "FAIL"}
        for diagnostic in diagnostics:
            click.echo(f"[{symbols[diagnostic.status]}] {diagnostic.name}: {diagnostic.detail}")
        passed = sum(item.status == "pass" for item in diagnostics)
        warnings = sum(item.status == "warn" for item in diagnostics)
        failures = sum(item.status == "fail" for item in diagnostics)
        click.echo(f"Doctor summary: {passed} passed, {warnings} warnings, {failures} failures.")
    if strict and any(item.status != "pass" for item in diagnostics):
        raise click.exceptions.Exit(1)


@click.command("ingest-zillow")
def ingest_zillow() -> None:
    """Load the local Zillow ZHVI CSVs into Region + MarketFactor rows. Run this first."""
    from app.services.data_sources import zillow

    data_dir = current_app.config["ZILLOW_DATA_DIR"]
    summary = zillow.ingest(
        data_dir, rent_data_dir=current_app.config["ZILLOW_RENT_DATA_DIR"], progress=click.echo
    )
    click.echo(
        f"Done. Upserted {summary.regions_upserted} regions and "
        f"{summary.factors_upserted} market-factor points from {len(summary.files)} files."
    )


@click.command("ingest-fred")
@click.option("--series", "series_codes", multiple=True, help="FRED series ID(s) to pull. Defaults to a built-in set if omitted.")
def ingest_fred(series_codes: tuple[str, ...]) -> None:
    """Pull national + state-level indicators from the FRED API. Requires FRED_API_KEY."""
    from app.services.data_sources import fred

    api_key = current_app.config["FRED_API_KEY"]
    if not api_key:
        raise click.UsageError("FRED_API_KEY is not set -- add it to your .env file first.")

    summary = fred.ingest(api_key, series_codes=list(series_codes) or None, progress=click.echo)
    click.echo(f"Done. Upserted {summary.factors_upserted} FRED market-factor points.")


@click.command("ingest-census")
@click.option("--year", "year", type=int, required=True, help="ACS 5-year estimate vintage to pull, e.g. 2022.")
def ingest_census(year: int) -> None:
    """Pull ACS demographic indicators from the Census API. Requires CENSUS_API_KEY."""
    from app.services.data_sources import census

    api_key = current_app.config["CENSUS_API_KEY"]
    if not api_key:
        raise click.UsageError("CENSUS_API_KEY is not set -- add it to your .env file first.")

    summary = census.ingest(api_key, year=year, progress=click.echo)
    click.echo(f"Done. Upserted {summary.factors_upserted} Census market-factor points.")


@click.command("ingest-professional-data")
@click.option(
    "--source",
    "sources",
    multiple=True,
    type=click.Choice(["bps", "bls", "fhfa", "hud", "hmda", "fema"]),
    help="Source(s) to load. Defaults to every configured official public extract.",
)
def ingest_professional_data(sources: tuple[str, ...]) -> None:
    """Load official BPS/BLS/FHFA/HUD/HMDA/FEMA CSV extracts from data/public/."""
    from app.services.data_sources import professional

    selected = sources or ("bps", "bls", "fhfa", "hud", "hmda", "fema")
    for source in selected:
        summary = professional.ingest(source, current_app.config["PUBLIC_DATA_DIR"], progress=click.echo)
        message = (
            f"{source.upper()}: {summary.factors_upserted:,} observations across "
            f"{summary.regions_matched:,} regions"
        )
        if summary.warning:
            message += f" — {summary.warning}"
        click.echo(message)


@click.command("train-model")
def train_model() -> None:
    """Train the investment-appreciation model and persist it if it beats the naive baseline."""
    from app.ml import train

    result = train.run(model_artifact_path=current_app.config["MODEL_ARTIFACT_PATH"])
    click.echo(
        f"Model MAE: {result.model_mae:.4f}  |  Naive baseline MAE: {result.baseline_mae:.4f}"
    )
    click.echo(
        "Training window: "
        f"{result.training_start} to {result.training_end}  |  "
        f"Holdout: {result.holdout_start} to {result.holdout_end}"
    )
    if result.saved:
        click.echo(f"Model beat the baseline -- saved as version {result.model_version}.")
    else:
        click.echo("Model did NOT beat the naive baseline -- not saved. Existing model artifact (if any) is unchanged.")


@click.command("score-regions")
def score_regions() -> None:
    """Score every region with the current trained model and persist InvestmentScore rows."""
    from app.services import scoring

    count = scoring.score_all_regions(model_artifact_path=current_app.config["MODEL_ARTIFACT_PATH"])
    click.echo(f"Scored {count} regions.")


@click.command("claim-legacy-data")
@click.option("--email", required=True, help="Email address of an existing workspace account.")
def claim_legacy_data(email: str) -> None:
    """Transfer pre-authentication listings/lenders from the local-admin backfill account."""
    from app.extensions import db
    from app.models import Lender, Listing, User

    target = db.session.scalar(db.select(User).where(User.email == email.strip().lower()))
    legacy = db.session.scalar(
        db.select(User).where(User.email == "local-admin@housing-intelligence.invalid")
    )
    if target is None:
        raise click.UsageError("No workspace account exists for that email.")
    if legacy is None:
        click.echo("No legacy account exists; nothing to transfer.")
        return
    listing_count = db.session.query(Listing).filter(Listing.user_id == legacy.id).update(
        {Listing.user_id: target.id}
    )
    lender_count = db.session.query(Lender).filter(Lender.user_id == legacy.id).update(
        {Lender.user_id: target.id}
    )
    db.session.commit()
    click.echo(f"Transferred {listing_count} listings and {lender_count} lenders to {target.email}.")


@click.command("refresh-market-data")
@click.option("--census-year", type=int, help="ACS vintage to refresh; defaults to CENSUS_DEFAULT_YEAR.")
@click.option("--skip-retrain", is_flag=True, help="Refresh sources without training/scoring the model.")
def refresh_market_data(census_year: int | None, skip_retrain: bool) -> None:
    """Refresh local Zillow + configured public APIs and re-evaluate analyses."""
    from app.services.refresh import refresh_market_data as run_refresh

    run = run_refresh(census_year=census_year, retrain=not skip_retrain)
    click.echo(f"Refresh {run.status.value}: run #{run.id}.")


@click.command("run-refresh-scheduler")
@click.option("--interval-hours", type=float, help="Polling interval; defaults to DATA_REFRESH_INTERVAL_HOURS.")
@click.option("--skip-retrain", is_flag=True, help="Refresh sources without training/scoring the model.")
def run_refresh_scheduler(interval_hours: float | None, skip_retrain: bool) -> None:
    """Run the refresh worker continuously; supervise this command with launchd/systemd."""
    from app.services.refresh import refresh_market_data as run_refresh

    interval = interval_hours or current_app.config["DATA_REFRESH_INTERVAL_HOURS"]
    if interval <= 0:
        raise click.UsageError("--interval-hours must be greater than zero.")
    click.echo(f"Starting refresh scheduler: every {interval:g} hours.")
    while True:
        try:
            run = run_refresh(retrain=not skip_retrain)
            click.echo(f"{run.completed_at.isoformat()} refresh {run.status.value}: run #{run.id}")
        except Exception as error:
            click.echo(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} refresh failed: {error}", err=True)
        time.sleep(interval * 60 * 60)


@click.command("refresh-area-snapshots")
@click.option(
    "--level",
    "levels",
    multiple=True,
    type=click.Choice(["metro", "zip"]),
    help="Geography level to recompute; defaults to metro.",
)
def refresh_area_snapshots(levels: tuple[str, ...]) -> None:
    """Rebuild deterministic scorecards without downloading or training data."""
    from app.models import RegionLevel
    from app.services.area_intelligence import refresh_area_snapshots as rebuild

    selected = tuple(RegionLevel(level) for level in (levels or ("metro",)))
    count = rebuild(selected)
    click.echo(f"Rebuilt {count} area scorecards.")


@click.command("reconcile-zillow-geography")
def reconcile_zillow_geography() -> None:
    """Repair Zillow ZIP state/metro links without reloading observations."""
    from app.services.data_sources import zillow

    count = zillow.reconcile_geography(
        current_app.config["ZILLOW_DATA_DIR"], progress=click.echo
    )
    click.echo(f"Reconciled {count:,} Zillow ZIP regions.")


@click.command("backtest-appreciation")
@click.option("--origins", type=int, default=3, show_default=True, help="Walk-forward test dates.")
def backtest_appreciation(origins: int) -> None:
    """Run and persist leakage-safe historical appreciation validation."""
    from app.services.backtesting import run_walk_forward_backtest

    if origins < 1:
        raise click.UsageError("--origins must be at least 1.")
    run = run_walk_forward_backtest(origins=origins)
    click.echo(
        f"Backtest #{run.id}: MAE {run.mae:.4f} | baseline {run.baseline_mae:.4f} | "
        f"directional accuracy {run.directional_accuracy:.1%} across {run.sample_count:,} rows."
    )


@click.command("create-demo-workspace")
@click.option("--email", required=True, help="Email for the new synthetic demo account.")
@click.option("--password", required=True, hide_input=True, help="Password for the new demo account.")
def create_demo_workspace(email: str, password: str) -> None:
    """Create a synthetic agent workspace; refuses to overwrite an existing account."""
    from app.extensions import db
    from app.models import (
        ActionItem,
        ActionItemPriority,
        BuyBox,
        ClientMatter,
        ClientMatterStage,
        Listing,
        ListingDecisionStatus,
        RentalComparable,
        User,
    )
    from app.services.decision_records import create_decision

    try:
        normalized_email = validate_email(email, check_deliverability=False).normalized
    except EmailNotValidError as error:
        raise click.UsageError(f"--email must be a valid sign-in email: {error}") from error
    if len(password) < 12:
        raise click.UsageError("--password must be at least 12 characters.")
    if db.session.scalar(db.select(User).where(User.email == normalized_email)) is not None:
        raise click.UsageError("A workspace already exists for that email; demo creation never overwrites data.")

    user = User(email=normalized_email, display_name="Demo agent")
    user.set_password(password)
    db.session.add(user)
    db.session.flush()
    matter = ClientMatter(
        user_id=user.id,
        display_name="Example buyer matter",
        stage=ClientMatterStage.ACTIVE,
        notes="Synthetic demo record. Replace or delete it after exploring the workflow.",
    )
    buy_box = BuyBox(
        user_id=user.id,
        name="Example cash-flow criteria",
        target_state="CA",
        target_city="San Diego",
        property_types=["Duplex", "Single Family"],
        max_price=Decimal("850000"),
        min_bedrooms=2,
        min_square_feet=1000,
        down_payment_pct=25,
        interest_rate_pct=6.5,
        loan_term_years=30,
        vacancy_rate_pct=5,
        min_monthly_cash_flow=Decimal("150"),
    )
    db.session.add_all([matter, buy_box])
    db.session.flush()
    listing = Listing(
        user_id=user.id,
        client_matter_id=matter.id,
        address_line1="123 Example Avenue",
        city="San Diego",
        state="CA",
        postal_code="92101",
        list_price=Decimal("720000"),
        listed_on=date.today(),
        property_type="Duplex",
        bedrooms=3,
        bathrooms=2,
        square_feet=1450,
        year_built=1995,
        estimated_monthly_rent=Decimal("5100"),
        annual_property_tax=Decimal("7800"),
        annual_insurance=Decimal("1800"),
        monthly_hoa=Decimal("0"),
        monthly_maintenance=Decimal("250"),
        notes="Synthetic listing for local exploration only; not a real property or recommendation.",
    )
    db.session.add(listing)
    db.session.flush()
    for number, rent, square_feet in ((101, 4950, 1400), (102, 5100, 1475), (103, 5250, 1500)):
        db.session.add(
            RentalComparable(
                user_id=user.id,
                listing_id=listing.id,
                address_label=f"{number} Sample Lane",
                city="San Diego",
                state="CA",
                postal_code="92101",
                property_type="Duplex",
                bedrooms=3,
                bathrooms=2,
                square_feet=square_feet,
                monthly_rent=Decimal(rent),
                observed_on=date.today() - timedelta(days=number - 100),
                source_label="Synthetic demo evidence",
                notes="Not a real rental comparable.",
            )
        )
    decision = create_decision(
        user=user,
        listing=listing,
        status=ListingDecisionStatus.RESEARCHING,
        notes="Synthetic decision record showing the immutable handoff workflow.",
        buy_box=buy_box,
    )
    db.session.add_all(
        [
            decision,
            ActionItem(
                user_id=user.id,
                client_matter_id=matter.id,
                listing_id=listing.id,
                title="Verify current rent concessions",
                notes="Synthetic action item; mark complete after exploring the task workflow.",
                due_on=date.today() + timedelta(days=2),
                priority=ActionItemPriority.HIGH,
            ),
        ]
    )
    db.session.commit()
    click.echo(
        "Created a synthetic private demo workspace for "
        f"{user.email}. Sign in, then explore Clients, Tasks, Underwrite, rental comps, and reports."
    )

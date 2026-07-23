"""Custom `flask` CLI commands. Registered on the app in app/__init__.py.

Ingestion has a strict order, since later steps depend on Region rows the earlier ones
create: ingest-zillow -> ingest-fred -> ingest-census -> train-model -> score-regions.
"""

import click
from flask import current_app


def register(app) -> None:
    app.cli.add_command(ingest_zillow)
    app.cli.add_command(ingest_fred)
    app.cli.add_command(ingest_census)
    app.cli.add_command(train_model)
    app.cli.add_command(score_regions)


@click.command("ingest-zillow")
def ingest_zillow() -> None:
    """Load the local Zillow ZHVI CSVs into Region + MarketFactor rows. Run this first."""
    from app.services.data_sources import zillow

    data_dir = current_app.config["ZILLOW_DATA_DIR"]
    summary = zillow.ingest(data_dir, progress=click.echo)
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


@click.command("train-model")
def train_model() -> None:
    """Train the investment-appreciation model and persist it if it beats the naive baseline."""
    from app.ml import train

    result = train.run(model_artifact_path=current_app.config["MODEL_ARTIFACT_PATH"])
    click.echo(
        f"Model MAE: {result.model_mae:.4f}  |  Naive baseline MAE: {result.baseline_mae:.4f}"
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

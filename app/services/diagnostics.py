"""Safe local deployment diagnostics for self-hosted Housing Intelligence installs."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

from alembic.script import ScriptDirectory
from flask import Flask
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.version import __version__


@dataclass(frozen=True)
class Diagnostic:
    status: str  # pass, warn, or fail
    name: str
    detail: str


def collect_diagnostics(app: Flask) -> list[Diagnostic]:
    """Return no-secret deployment checks without downloading data or mutating state."""
    return [
        Diagnostic("pass", "Application version", __version__),
        _database_diagnostic(),
        _migration_diagnostic(),
        _secret_key_diagnostic(app),
        *_directory_diagnostics(app),
        _model_artifact_diagnostic(app),
        *_optional_integration_diagnostics(app),
    ]


def diagnostics_as_dicts(diagnostics: list[Diagnostic]) -> list[dict[str, str]]:
    return [asdict(diagnostic) for diagnostic in diagnostics]


def _database_diagnostic() -> Diagnostic:
    try:
        db.session.execute(text("SELECT 1"))
        return Diagnostic("pass", "Database", f"Reachable via {db.engine.dialect.name}.")
    except SQLAlchemyError:
        db.session.rollback()
        return Diagnostic("fail", "Database", "Not reachable. Check DATABASE_URL and that PostgreSQL is running.")


def _migration_diagnostic() -> Diagnostic:
    try:
        tables = set(inspect(db.engine).get_table_names())
    except SQLAlchemyError:
        return Diagnostic("fail", "Migrations", "Cannot inspect schema because the database is unavailable.")
    if "alembic_version" not in tables:
        return Diagnostic("warn", "Migrations", "No Alembic revision table found; run flask db upgrade.")
    try:
        current = db.session.execute(text("SELECT version_num FROM alembic_version")).scalar()
        migration_config = app_migrate_config()
        heads = set(ScriptDirectory.from_config(migration_config).get_heads())
    except (SQLAlchemyError, OSError):
        db.session.rollback()
        return Diagnostic("warn", "Migrations", "Could not determine the current Alembic revision.")
    if current in heads:
        return Diagnostic("pass", "Migrations", f"At current revision {current}.")
    return Diagnostic("fail", "Migrations", f"Database revision {current or 'unknown'} is not at head; run flask db upgrade.")


def app_migrate_config():
    """Use the configured Flask-Migrate instance without relying on version-specific exports."""
    from flask import current_app

    return current_app.extensions["migrate"].migrate.get_config()


def _secret_key_diagnostic(app: Flask) -> Diagnostic:
    value = app.config.get("SECRET_KEY", "")
    insecure_values = {"", "dev-only-insecure-key", "change-me"}
    if value in insecure_values or len(value) < 32:
        return Diagnostic("warn", "Session secret", "Use a unique SECRET_KEY of at least 32 characters before production.")
    return Diagnostic("pass", "Session secret", "A non-default signing secret is configured.")


def _directory_diagnostics(app: Flask) -> list[Diagnostic]:
    return [
        _directory_diagnostic("Zillow home-value data", app.config["ZILLOW_DATA_DIR"]),
        _directory_diagnostic("Zillow rent data", app.config["ZILLOW_RENT_DATA_DIR"]),
        _directory_diagnostic("Official public-data extracts", app.config["PUBLIC_DATA_DIR"]),
    ]


def _directory_diagnostic(name: str, configured_path) -> Diagnostic:
    path = Path(configured_path)
    if not path.is_dir():
        return Diagnostic("warn", name, f"Directory is absent: {path}. Create it before loading this source.")
    csv_count = sum(1 for _ in path.glob("*.csv"))
    if csv_count:
        return Diagnostic("pass", name, f"Found {csv_count} CSV file{'s' if csv_count != 1 else ''} in {path}.")
    return Diagnostic("warn", name, f"Directory exists but contains no CSV files: {path}.")


def _model_artifact_diagnostic(app: Flask) -> Diagnostic:
    path = Path(app.config["MODEL_ARTIFACT_PATH"])
    if path.is_file():
        return Diagnostic("pass", "Investment model", f"Model artifact is present at {path}.")
    return Diagnostic("warn", "Investment model", "No trained model artifact yet; score generation remains unavailable.")


def _optional_integration_diagnostics(app: Flask) -> list[Diagnostic]:
    diagnostics: list[Diagnostic] = []
    for label, key in (("FRED", "FRED_API_KEY"), ("Census", "CENSUS_API_KEY"), ("HUD FMR", "HUD_API_TOKEN")):
        diagnostics.append(
            Diagnostic(
                "pass" if app.config.get(key) else "warn",
                label,
                "Configured." if app.config.get(key) else "Optional credential is not configured.",
            )
        )
    google_id = bool(app.config.get("GOOGLE_CLIENT_ID"))
    google_secret = bool(app.config.get("GOOGLE_CLIENT_SECRET"))
    if google_id and google_secret:
        diagnostics.append(Diagnostic("pass", "Google sign-in", "Client ID and secret are configured."))
    elif google_id or google_secret:
        diagnostics.append(Diagnostic("warn", "Google sign-in", "Configure both Google client ID and secret, or neither."))
    else:
        diagnostics.append(Diagnostic("warn", "Google sign-in", "Optional; email/password sign-in remains available."))
    diagnostics.append(
        Diagnostic(
            "pass" if app.config.get("OPENAI_API_KEY") else "warn",
            "AI area briefs",
            "Configured for on-demand area briefs." if app.config.get("OPENAI_API_KEY") else "Optional; on-demand area briefs are disabled.",
        )
    )
    return diagnostics

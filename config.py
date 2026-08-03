"""Application configuration, loaded from environment variables / .env."""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _environment_flag(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


class Config:
    """Base config shared by every environment."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-insecure-key")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", "postgresql+psycopg://localhost/housing_analysis"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # reject unexpectedly large browser uploads
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _environment_flag("SESSION_COOKIE_SECURE")
    WTF_CSRF_TIME_LIMIT = 3600
    ENABLE_HSTS = _environment_flag("ENABLE_HSTS")

    FRED_API_KEY = os.environ.get("FRED_API_KEY", "")
    CENSUS_API_KEY = os.environ.get("CENSUS_API_KEY", "")
    BLS_API_KEY = os.environ.get("BLS_API_KEY", "")
    HUD_API_TOKEN = os.environ.get("HUD_API_TOKEN", "")
    GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "")
    GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "")
    OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
    OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
    CENSUS_DEFAULT_YEAR = int(os.environ.get("CENSUS_DEFAULT_YEAR", "2024"))
    DATA_REFRESH_INTERVAL_HOURS = int(os.environ.get("DATA_REFRESH_INTERVAL_HOURS", "24"))
    ZILLOW_REFRESH_MONTHS = int(os.environ.get("ZILLOW_REFRESH_MONTHS", "36"))
    AREA_REVIEW_DAYS = int(os.environ.get("AREA_REVIEW_DAYS", "30"))
    LISTING_REVIEW_DAYS = int(os.environ.get("LISTING_REVIEW_DAYS", "14"))
    RENT_COMP_MAX_IMPORT_ROWS = int(os.environ.get("RENT_COMP_MAX_IMPORT_ROWS", "1000"))

    # Resolved relative to BASE_DIR so it works regardless of the process's cwd.
    MODEL_ARTIFACT_PATH = str(
        BASE_DIR / os.environ.get("MODEL_ARTIFACT_PATH", "instance/models/investment_model.joblib")
    )

    ZILLOW_DATA_DIR = BASE_DIR / "data" / "zillow_zhvi"
    ZILLOW_RENT_DATA_DIR = BASE_DIR / "data" / "zillow_zori"
    PUBLIC_DATA_DIR = BASE_DIR / os.environ.get("PUBLIC_DATA_DIR", "data/public")
    SAN_DIEGO_PARCEL_SERVICE_URL = os.environ.get(
        "SAN_DIEGO_PARCEL_SERVICE_URL",
        "https://gis-public.sandiegocounty.gov/arcgis/rest/services/WorkflowLayers/FeatureServer/0",
    )
    SAN_DIEGO_ADDRESS_SERVICE_URL = os.environ.get(
        "SAN_DIEGO_ADDRESS_SERVICE_URL",
        "https://gis-public.sandiegocounty.gov/arcgis/rest/services/sdep_warehouse/ADDRAPN/FeatureServer/0",
    )
    LOS_ANGELES_PARCEL_SERVICE_URL = os.environ.get(
        "LOS_ANGELES_PARCEL_SERVICE_URL",
        "https://egispais.gis.lacounty.gov/pais/rest/services/PAIS/pais_parcels/MapServer/0",
    )
    LOS_ANGELES_SALES_SERVICE_URL = os.environ.get(
        "LOS_ANGELES_SALES_SERVICE_URL",
        "https://egispais.gis.lacounty.gov/pais/rest/services/PAIS/pais_sales_parcels/MapServer/0",
    )


class DevelopmentConfig(Config):
    DEBUG = True


class ProductionConfig(Config):
    DEBUG = False
    # HTTPS is mandatory in production unless an explicitly local container setup opts out.
    SESSION_COOKIE_SECURE = not _environment_flag("ALLOW_INSECURE_COOKIES")
    PREFERRED_URL_SCHEME = "https"


class TestingConfig(Config):
    """Used by the test suite: isolated SQLite DB, CSRF off so forms are easy to post to."""

    TESTING = True
    WTF_CSRF_ENABLED = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"


CONFIG_BY_NAME = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
}

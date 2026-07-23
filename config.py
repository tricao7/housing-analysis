"""Application configuration, loaded from environment variables / .env."""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


class Config:
    """Base config shared by every environment."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-insecure-key")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", "postgresql+psycopg://localhost/housing_analysis"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    FRED_API_KEY = os.environ.get("FRED_API_KEY", "")
    CENSUS_API_KEY = os.environ.get("CENSUS_API_KEY", "")

    # Resolved relative to BASE_DIR so it works regardless of the process's cwd.
    MODEL_ARTIFACT_PATH = str(
        BASE_DIR / os.environ.get("MODEL_ARTIFACT_PATH", "instance/models/investment_model.joblib")
    )

    ZILLOW_DATA_DIR = BASE_DIR / "data" / "zillow_zhvi"


class DevelopmentConfig(Config):
    DEBUG = True


class ProductionConfig(Config):
    DEBUG = False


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

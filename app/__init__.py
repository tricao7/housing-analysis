"""Application factory for the Housing Market Monitor Flask app.

Using the factory pattern (rather than a module-level `app = Flask(__name__)`) keeps the
app importable without side effects, which is what lets Flask-Migrate, the test suite, and
the `flask` CLI all construct independent app instances pointed at different configs.
"""

import os

from flask import Flask

from app.extensions import csrf, db, migrate
from config import CONFIG_BY_NAME


def create_app(config_name: str | None = None) -> Flask:
    config_name = config_name or os.environ.get("FLASK_ENV", "development")

    app = Flask(__name__)
    app.config.from_object(CONFIG_BY_NAME[config_name])

    db.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)

    from app import models  # noqa: F401  (registers model classes with SQLAlchemy metadata)

    _register_blueprints(app)
    _register_cli(app)

    return app


def _register_blueprints(app: Flask) -> None:
    from app.blueprints.dashboard import bp as dashboard_bp
    from app.blueprints.investment import bp as investment_bp
    from app.blueprints.listings import bp as listings_bp
    from app.blueprints.markets import bp as markets_bp
    from app.blueprints.scenarios import bp as scenarios_bp

    app.register_blueprint(dashboard_bp)
    app.register_blueprint(markets_bp, url_prefix="/markets")
    app.register_blueprint(listings_bp, url_prefix="/listings")
    app.register_blueprint(scenarios_bp, url_prefix="/listings/<int:listing_id>/scenarios")
    app.register_blueprint(investment_bp, url_prefix="/investment")


def _register_cli(app: Flask) -> None:
    from app import cli

    cli.register(app)

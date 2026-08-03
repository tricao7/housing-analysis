"""Application factory for the Housing Market Monitor Flask app.

Using the factory pattern (rather than a module-level `app = Flask(__name__)`) keeps the
app importable without side effects, which is what lets Flask-Migrate, the test suite, and
the `flask` CLI all construct independent app instances pointed at different configs.
"""

import os
import uuid

from flask import Flask, g

from app.extensions import csrf, db, login_manager, migrate
from config import CONFIG_BY_NAME


def create_app(config_name: str | None = None) -> Flask:
    config_name = config_name or os.environ.get("FLASK_ENV", "development")

    app = Flask(__name__)
    app.config.from_object(CONFIG_BY_NAME[config_name])
    _validate_runtime_configuration(app, config_name)

    db.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)
    login_manager.init_app(app)

    from app import models  # noqa: F401  (registers model classes with SQLAlchemy metadata)

    @login_manager.user_loader
    def load_user(user_id: str):
        return db.session.get(models.User, int(user_id))

    _register_blueprints(app)
    _register_cli(app)
    _register_request_correlation(app)
    _register_security_headers(app)

    @app.context_processor
    def inject_application_version():
        from app.version import __version__

        return {"app_version": __version__}

    return app


def _validate_runtime_configuration(app: Flask, config_name: str) -> None:
    """Refuse unsafe production startup instead of silently using development secrets."""
    if config_name != "production":
        return
    secret_key = app.config.get("SECRET_KEY", "")
    if secret_key == "dev-only-insecure-key" or len(secret_key) < 32:
        raise RuntimeError("Production requires a unique SECRET_KEY of at least 32 characters.")


def _register_security_headers(app: Flask) -> None:
    """Apply a conservative browser-security baseline without hiding application errors."""

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; base-uri 'self'; frame-ancestors 'self'; "
            "form-action 'self'; img-src 'self' data:; object-src 'none'; "
            "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline'",
        )
        if app.config["ENABLE_HSTS"]:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response


def _register_request_correlation(app: Flask) -> None:
    """Attach a generated, non-user-derived request ID for safe support correlation."""

    @app.before_request
    def assign_request_id():
        # Never reflect a caller-provided ID: it could be used to spoof support/log correlation.
        g.request_id = uuid.uuid4().hex

    @app.after_request
    def attach_request_id(response):
        response.headers["X-Request-ID"] = g.request_id
        return response


def _register_blueprints(app: Flask) -> None:
    from app.blueprints.dashboard import bp as dashboard_bp
    from app.blueprints.auth import bp as auth_bp
    from app.blueprints.backtests import bp as backtests_bp
    from app.blueprints.investment import bp as investment_bp
    from app.blueprints.intelligence import bp as intelligence_bp
    from app.blueprints.listings import bp as listings_bp
    from app.blueprints.markets import bp as markets_bp
    from app.blueprints.ops import bp as ops_bp
    from app.blueprints.scenarios import bp as scenarios_bp
    from app.blueprints.workspace import bp as workspace_bp

    app.register_blueprint(dashboard_bp)
    app.register_blueprint(auth_bp, url_prefix="/auth")
    app.register_blueprint(backtests_bp, url_prefix="/backtests")
    app.register_blueprint(markets_bp, url_prefix="/markets")
    app.register_blueprint(listings_bp, url_prefix="/listings")
    app.register_blueprint(scenarios_bp, url_prefix="/listings/<int:listing_id>/scenarios")
    app.register_blueprint(investment_bp, url_prefix="/investment")
    app.register_blueprint(intelligence_bp, url_prefix="/intelligence")
    app.register_blueprint(workspace_bp, url_prefix="/workspace")
    app.register_blueprint(ops_bp)


def _register_cli(app: Flask) -> None:
    from app import cli

    cli.register(app)

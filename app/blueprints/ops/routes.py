"""Minimal health and readiness endpoints for load balancers and container orchestration."""

from flask import jsonify
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.blueprints.ops import bp
from app.extensions import db
from app.version import __version__


@bp.get("/healthz")
def healthz():
    """The web process is alive; this deliberately avoids external dependencies."""
    return jsonify(status="ok", version=__version__), 200


@bp.get("/readyz")
def readyz():
    """The app can reach its required database dependency."""
    try:
        db.session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify(status="unavailable", dependency="database"), 503
    return jsonify(status="ready", version=__version__), 200

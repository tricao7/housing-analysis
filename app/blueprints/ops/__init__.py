"""Unauthenticated operational endpoints for process and database health checks."""

from flask import Blueprint

bp = Blueprint("ops", __name__)

from app.blueprints.ops import routes  # noqa: E402,F401

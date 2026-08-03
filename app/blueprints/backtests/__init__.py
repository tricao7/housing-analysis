from flask import Blueprint

bp = Blueprint("backtests", __name__)

from app.blueprints.backtests import routes  # noqa: E402,F401

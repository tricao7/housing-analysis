from flask import Blueprint

bp = Blueprint("markets", __name__)

from app.blueprints.markets import routes  # noqa: E402,F401  (registers routes on import)

from flask import Blueprint

bp = Blueprint("scenarios", __name__)

from app.blueprints.scenarios import routes  # noqa: E402,F401  (registers routes on import)

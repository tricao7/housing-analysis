from flask import Blueprint

bp = Blueprint("investment", __name__)

from app.blueprints.investment import routes  # noqa: E402,F401  (registers routes on import)

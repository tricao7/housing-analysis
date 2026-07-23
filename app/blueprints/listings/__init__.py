from flask import Blueprint

bp = Blueprint("listings", __name__)

from app.blueprints.listings import routes  # noqa: E402,F401  (registers routes on import)

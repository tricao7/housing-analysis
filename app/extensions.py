"""Flask extension instances, created unbound so they can be initialized in the app factory.

Kept in their own module (rather than inside __init__.py) so blueprints and services can
`from app.extensions import db` without triggering circular imports with create_app().
"""

from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from flask_wtf import CSRFProtect
from flask_login import LoginManager

db = SQLAlchemy()
migrate = Migrate()
csrf = CSRFProtect()
login_manager = LoginManager()
login_manager.login_view = "auth.login"
login_manager.login_message_category = "error"

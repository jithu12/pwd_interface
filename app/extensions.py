"""Flask extensions initialization."""
from __future__ import annotations

from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect
from flask_mailman import Mail

# Initialize extensions (unbound)
db = SQLAlchemy()
migrate = Migrate()
login_manager = LoginManager()
csrf = CSRFProtect()
mail = Mail()


def init_extensions(app: Flask) -> None:
    """Bind extensions to the Flask app."""
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)
    mail.init_app(app)

    # Flask-Login configuration
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please sign in to access the Accessibility Hub."
    login_manager.login_message_category = "info"
    login_manager.session_protection = "strong"

    # User loader callback
    @login_manager.user_loader
    def load_user(user_id):
        from app.models.user import User
        import uuid
        try:
            return db.session.get(User, uuid.UUID(user_id))
        except (ValueError, TypeError):
            return None

    # Import models to register them with SQLAlchemy
    from app.models import user, role_permission  # noqa: F401
    from app.models import request as request_model  # noqa: F401
    from app.models import interpreter, accommodation, issue  # noqa: F401
    from app.models import preference, content, media, blog, email_outbox, audit  # noqa: F401
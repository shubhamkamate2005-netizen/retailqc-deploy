"""Application factory for RetailQC."""
import os
from datetime import datetime

from flask import Flask, flash, jsonify, redirect, request, url_for
from flask_login import LoginManager
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFError, CSRFProtect

from config import Config

db = SQLAlchemy()
login_manager = LoginManager()
csrf = CSRFProtect()


def _add_missing_history_columns():
    """Older databases lack the newer History columns. Add them so existing records keep working."""
    from sqlalchemy import inspect, text

    inspector = inspect(db.engine)
    if "histories" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("histories")}
    wanted = {
        "object_name": "VARCHAR(120)",
        "category": "VARCHAR(64)",
        "brand": "VARCHAR(120)",
        "explanation": "TEXT",
        "defects_json": "TEXT",
        "recommended_action": "VARCHAR(64)",
        "analysis_json": "TEXT",
    }
    with db.engine.begin() as conn:
        for name, ddl in wanted.items():
            if name not in existing:
                conn.execute(text(f"ALTER TABLE histories ADD COLUMN {name} {ddl}"))


def create_app(config_class=Config):
    app = Flask(
        __name__,
        template_folder="views/templates",
        static_folder="views/static",
    )
    app.config.from_object(config_class)

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    os.makedirs(app.instance_path, exist_ok=True)
    os.makedirs(os.path.dirname(app.config["MODEL_PATH"]), exist_ok=True)

    db.init_app(app)
    csrf.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please login to access this page."
    login_manager.login_message_category = "info"

    from app.models import User  # noqa: WPS433 (imported here to avoid circular imports)

    @login_manager.user_loader
    def load_user(user_id):
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    @login_manager.unauthorized_handler
    def unauthorized():
        # API calls get JSON; page requests are redirected to the login page.
        if "/api/" in request.path:
            return jsonify(success=False, error="Authentication required."), 401
        flash(login_manager.login_message, "info")
        target = request.full_path.rstrip("?") if request.method == "GET" else None
        return redirect(url_for("auth.login", next=target))

    from app.controllers.auth_controller import auth_bp
    from app.controllers.home_controller import home_bp
    from app.controllers.product_controller import product_bp
    from app.controllers.history_controller import history_bp
    from app.controllers.analytics_controller import analytics_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(home_bp)
    app.register_blueprint(product_bp)
    app.register_blueprint(history_bp)
    app.register_blueprint(analytics_bp)

    @app.errorhandler(CSRFError)
    def handle_csrf_error(_err):
        return jsonify(success=False, error="Your session expired. Refresh the page and try again."), 400

    @app.errorhandler(413)
    def handle_too_large(_err):
        return jsonify(success=False, error="Image is too large. The limit is 16 MB."), 413

    @app.context_processor
    def inject_globals():
        return {"current_year": datetime.utcnow().year}

    with app.app_context():
        db.create_all()
        _add_missing_history_columns()

    return app

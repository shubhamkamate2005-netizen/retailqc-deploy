from flask import Blueprint, render_template
from flask_login import current_user, login_required

from app.models import History

home_bp = Blueprint("home", __name__)


@home_bp.route("/")
def home():
    return render_template("main/home.html")


@home_bp.route("/about")
def about():
    return render_template("main/about.html")


@home_bp.route("/dashboard")
@login_required
def dashboard():
    stats = History.stats_for(current_user.id)
    recent = (
        History.query.filter_by(user_id=current_user.id)
        .order_by(History.created_at.desc())
        .limit(5)
        .all()
    )
    return render_template("main/predict.html", stats=stats, recent=recent)

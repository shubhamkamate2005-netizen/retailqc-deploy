import re

from email_validator import EmailNotValidError, validate_email
from flask import Blueprint, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy.exc import IntegrityError

from app import db
from app.models import User

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")


def _error(message, status):
    return jsonify(success=False, error=message), status


@auth_bp.route("/login")
def login():
    if current_user.is_authenticated:
        return redirect(url_for("home.home"))
    return render_template("auth/login.html")


@auth_bp.route("/register")
def register():
    if current_user.is_authenticated:
        return redirect(url_for("home.home"))
    return render_template("auth/register.html")


@auth_bp.route("/api/register", methods=["POST"])
def api_register():
    data = request.get_json(silent=True) or {}
    username = str(data.get("username", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))

    if not username or not email or not password:
        return _error("Username, email and password are required.", 400)
    if not USERNAME_RE.match(username):
        return _error("Username must be 3-32 characters: letters, numbers, dots, dashes or underscores.", 400)
    try:
        email = validate_email(email, check_deliverability=False).normalized
    except EmailNotValidError:
        return _error("Enter a valid email address.", 400)
    if len(password) < 6:
        return _error("Password must be at least 6 characters.", 400)

    if User.query.filter(db.func.lower(User.username) == username.lower()).first():
        return _error("That username is already taken.", 409)
    if User.query.filter(User.email == email).first():
        return _error("That email is already registered.", 409)

    user = User(username=username, email=email)
    user.set_password(password)
    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return _error("That username or email is already registered.", 409)

    return jsonify(success=True, message="Account created. You can sign in now."), 201


@auth_bp.route("/api/login", methods=["POST"])
def api_login():
    data = request.get_json(silent=True) or {}
    identity = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))

    if not identity or not password:
        return _error("Enter your username or email and your password.", 400)

    user = User.query.filter((User.username == identity) | (User.email == identity.lower())).first()
    if user is None or not user.check_password(password):
        return _error("Incorrect username/email or password.", 401)

    login_user(user, remember=True)
    return jsonify(success=True, username=user.username)


@auth_bp.route("/api/logout", methods=["POST"])
@login_required
def api_logout():
    logout_user()
    return jsonify(success=True)

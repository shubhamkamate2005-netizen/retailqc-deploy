"""Application configuration for RetailQC."""
import os
from datetime import timedelta

from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key-change-me")

    # Relative sqlite paths are created inside the Flask instance/ folder.
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL", "sqlite:///retail_qc.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    UPLOAD_FOLDER = os.path.join(BASE_DIR, "app", "views", "static", "uploads")
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16 MB
    ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "bmp", "webp"}

    MODEL_PATH = os.path.join(BASE_DIR, "app", "models", "saved_model", "quality_model.h5")

    # --- Gemini (values come from .env) ---
    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip()
    GEMINI_TIMEOUT = int(os.environ.get("GEMINI_TIMEOUT", "90"))  # seconds
    PREDICTOR_BACKEND = os.environ.get("PREDICTOR_BACKEND", "gemini").strip().lower()  # 'gemini' | 'cnn'
    # Also run the local CNN next to Gemini: gives a second opinion, a Grad-CAM heatmap and the agreement stats.
    COMPARE_WITH_CNN = os.environ.get("COMPARE_WITH_CNN", "true").strip().lower() in ("1", "true", "yes", "on")
    REPORTS_DIR = os.path.join(BASE_DIR, "reports")

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_DURATION = timedelta(days=14)
    REMEMBER_COOKIE_HTTPONLY = True


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    WTF_CSRF_ENABLED = False

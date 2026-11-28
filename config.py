"""
SecureDoc AI - application configuration.

All secrets (database password, Flask secret key) are read from environment
variables. A local `.env` file is loaded automatically if present
(copy `.env.example` to `.env` and fill in your own values).
"""
import os

from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


def _int_env(name, default):
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


class Config:
    # ---- Flask ----
    SECRET_KEY = os.environ.get("FLASK_SECRET_KEY") or os.urandom(32).hex()
    DEBUG = os.environ.get("FLASK_DEBUG", "0") == "1"

    # ---- MySQL (never hard-code the password) ----
    DB_HOST = os.environ.get("DB_HOST", "localhost")
    DB_PORT = _int_env("DB_PORT", 3306)
    DB_USER = os.environ.get("DB_USER", "securedoc_user")
    DB_PASSWORD = os.environ.get("DB_PASSWORD", "")
    DB_NAME = os.environ.get("DB_NAME", "securedoc_ai")

    # ---- File handling ----
    UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
    PROCESSED_FOLDER = os.path.join(BASE_DIR, "processed")
    MAX_UPLOAD_MB = _int_env("MAX_UPLOAD_MB", 10)
    MAX_CONTENT_LENGTH = MAX_UPLOAD_MB * 1024 * 1024  # Flask rejects bigger bodies with 413
    ALLOWED_EXTENSIONS = {"pdf", "txt"}

    # Characters of text returned in previews (keeps API responses small)
    PREVIEW_CHAR_LIMIT = _int_env("PREVIEW_CHAR_LIMIT", 20000)

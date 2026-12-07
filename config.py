"""
Configuration for SaaSGuard.

Every secret (Flask secret key, API keys) is read from environment variables.
Locally those come from a .env file that python-dotenv loads; the .env file is
listed in .gitignore so it is never committed. Nothing secret is written in code.
"""
import os

from dotenv import load_dotenv

# Read the .env file (if present) into os.environ before anything else runs.
load_dotenv()


def _int_env(name, default):
    """Read a whole number from the environment, falling back safely if it is missing or invalid."""
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


class Config:
    # --- Secrets: only ever loaded from the environment ---
    SECRET_KEY = os.environ.get("SECRET_KEY")
    RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "")
    OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")

    # --- Non-secret settings (still configurable per environment) ---
    DATABASE_PATH = os.environ.get("DATABASE_PATH", "saasguard.db")
    ALERT_EMAIL_TO = os.environ.get("ALERT_EMAIL_TO", "")
    # Resend's shared test sender works without verifying a domain.
    ALERT_EMAIL_FROM = os.environ.get("ALERT_EMAIL_FROM", "SaaSGuard <onboarding@resend.dev>")
    ALERT_WINDOW_DAYS = _int_env("ALERT_WINDOW_DAYS", 30)
    OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-5.4-nano")
    OPENAI_BASE_URL = os.environ.get("OPENAI_BASE_URL", "")  # leave blank for the default OpenAI endpoint

    # --- Cookie hardening ---
    SESSION_COOKIE_HTTPONLY = True      # JavaScript cannot read the session cookie
    SESSION_COOKIE_SAMESITE = "Lax"     # cookie is not sent on cross-site POSTs
    WTF_CSRF_TIME_LIMIT = None          # CSRF tokens last for the whole session

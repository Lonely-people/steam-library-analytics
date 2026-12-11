"""Application configuration, read from environment variables with safe defaults."""

import os
import secrets

from dotenv import load_dotenv

load_dotenv()

# A configured-but-placeholder key would make every session forgeable, so it
# is treated exactly like an empty value: fall back to a per-process random
# key (login state then ends on restart, which is acceptable for local use).
_PLACEHOLDER_SECRET = "REPLACE_ME"


def resolve_secret_key() -> str:
    """Return the configured session key, or a per-process random fallback.

    This is read at app creation time (not class-definition time) so a new
    process or a test that sets the environment before creating the app sees
    the configured value. A configured-but-placeholder key is ignored because
    it would make every session forgeable.
    """
    configured = (os.environ.get("FLASK_SECRET_KEY") or "").strip()
    if configured and configured != _PLACEHOLDER_SECRET:
        return configured
    return secrets.token_hex(32)


def _get_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


class Config:
    """Flask and external service settings for local development."""

    FLASK_HOST = os.environ.get("FLASK_HOST", "127.0.0.1")
    FLASK_PORT = _get_int("FLASK_PORT", 5000)
    FLASK_DEBUG = os.environ.get("FLASK_DEBUG", "false").lower() == "true"

    DB_HOST = os.environ.get("DB_HOST", "127.0.0.1")
    DB_PORT = _get_int("DB_PORT", 15432)
    # No default database or role: a silent fallback would point a fresh
    # clone at the developer's populated database. validate_config() in
    # database/db.py refuses to connect until these are set explicitly.
    DB_NAME = os.environ.get("DB_NAME", "")
    DB_USER = os.environ.get("DB_USER", "")
    DB_PASSWORD = os.environ.get("DB_PASSWORD", "")
    DB_SSLMODE = os.environ.get("DB_SSLMODE", "prefer")

    STEAM_API_KEY = os.environ.get("STEAM_API_KEY", "")
    STEAM_ID64 = os.environ.get("STEAM_ID64", "")
    STEAM_HTTP_TIMEOUT = _get_int("STEAM_HTTP_TIMEOUT", 20)

    # A value for tests/typing; the live app uses resolve_secret_key() at
    # creation time so environment changes before create_app are honoured.
    FLASK_SECRET_KEY = resolve_secret_key()
    # Empty means "derive the OpenID return_to from the incoming request".
    APP_BASE_URL = (os.environ.get("APP_BASE_URL") or "").strip()
    STEAM_OPENID_URL = "https://steamcommunity.com/openid/login"

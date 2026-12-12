"""Steam OpenID 2.0 login routes and session-backed current-user endpoint.

The session stores only public profile fields. It never carries the Steam
API key, passwords or cookies. Login state survives restarts only when a
stable ``FLASK_SECRET_KEY`` is configured.
"""

from __future__ import annotations

import secrets
from urllib.parse import urlsplit

from flask import Blueprint, Response, current_app, jsonify, redirect, request, session

from config import Config
from services import steam_api, steam_auth, sync_service

bp = Blueprint("auth", __name__)

_SESSION_USER = "steam_user"
_SESSION_NONCE = "openid_nonce"
_SESSION_RETURN_TO = "openid_return_to"
_SESSION_NOTICE = "login_sync_notice"


def _base_url() -> str:
    """OpenID return target: explicit APP_BASE_URL, else the request origin."""
    if Config.APP_BASE_URL:
        return Config.APP_BASE_URL.rstrip("/")
    return request.host_url.rstrip("/")


def _safe_next(value: str | None) -> str:
    """Only allow same-origin relative paths, to avoid open redirects."""
    if not value or not value.startswith("/") or value.startswith("//"):
        return ""
    # Browsers can treat "\" as "/", turning "/\evil.com" into "//evil.com".
    if "\\" in value or any(ord(char) < 32 for char in value):
        return ""
    parts = urlsplit(value)
    if parts.scheme or parts.netloc:
        return ""
    return value


@bp.get("/auth/steam/login")
def steam_login():
    nonce = secrets.token_urlsafe(24)
    next_path = _safe_next(request.args.get("next"))
    return_to = steam_auth.build_return_to(_base_url(), nonce, next_path)
    realm = _base_url()

    session[_SESSION_NONCE] = nonce
    session[_SESSION_RETURN_TO] = return_to
    return redirect(steam_auth.build_login_url(return_to, realm, nonce))


@bp.get("/auth/steam/callback")
def steam_callback():
    # Consume the pending login state even on failure, so the same callback
    # cannot be accepted again without starting a fresh login.
    expected_return_to = session.pop(_SESSION_RETURN_TO, "")
    expected_nonce = session.pop(_SESSION_NONCE, "")
    # The callback target is the same-origin relative path baked into
    # return_to at login time (re-validated here to be safe).
    target = _safe_next(request.args.get("next")) or "/library"

    def failure(key: str) -> Response:
        session[_SESSION_NOTICE] = {"ok": False, "key": key, "detail": None}
        return redirect(target)

    if not expected_return_to or not expected_nonce:
        return failure("login.error_state")
    if request.args.get("state") != expected_nonce:
        return failure("login.error_state")

    try:
        steam_id64 = steam_auth.verify_callback(
            request.args.to_dict(), expected_return_to, expected_nonce
        )
    except steam_auth.SteamOpenIDError:
        current_app.logger.warning("Steam OpenID verification failed")
        return failure("login.error_verify")

    try:
        summary = steam_api.fetch_player_summary(steam_id64)
    except steam_api.SteamAPIError as exc:
        current_app.logger.warning("Steam player summary failed: %s", type(exc).__name__)
        key = (
            "login.error_profile_config"
            if isinstance(exc, steam_api.SteamConfigError)
            else "login.error_profile"
        )
        return failure(key)

    session[_SESSION_USER] = {
        "steam_id64": summary.steam_id64,
        "persona_name": summary.persona_name,
        "avatar_url": summary.avatar_url,
        "profile_url": summary.profile_url,
    }

    # A failed sync keeps the user logged in but tells them what happened.
    result = sync_service.sync_steam_library(steam_id64=steam_id64)
    if result.status == "success":
        session[_SESSION_NOTICE] = {
            "ok": True,
            "key": "login.synced",
            "fetched_count": result.fetched_count,
            "created_count": result.created_count,
            "updated_count": result.updated_count,
        }
    else:
        key = {
            "privacy": "login.error_privacy",
            "config": "login.error_config",
            "api_key_rejected": "login.error_api_key_rejected",
        }.get(result.error_code or "", "login.error_sync")
        session[_SESSION_NOTICE] = {"ok": False, "key": key, "detail": None}
    return redirect(target)


@bp.post("/auth/logout")
def steam_logout():
    for key in (_SESSION_USER, _SESSION_NONCE, _SESSION_RETURN_TO, _SESSION_NOTICE):
        session.pop(key, None)
    return jsonify({"authenticated": False})


@bp.get("/api/auth/me")
def current_user():
    user = session.get(_SESSION_USER)
    # The sync notice is a one-time message; polling this endpoint later
    # should not display an old login result again.
    notice = session.pop(_SESSION_NOTICE, None)
    configured_fallback = steam_api.configured_steam_id() is not None
    if not user:
        return jsonify(
            {
                "authenticated": False,
                "configured_fallback": configured_fallback,
                "notice": notice,
            }
        )
    return jsonify(
        {
            "authenticated": True,
            "steam_id64": user.get("steam_id64"),
            "persona_name": user.get("persona_name"),
            "avatar_url": user.get("avatar_url"),
            "profile_url": user.get("profile_url"),
            "notice": notice,
        }
    )

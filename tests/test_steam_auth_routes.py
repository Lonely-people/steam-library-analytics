# 使用测试数据验证 steam auth routes 相关行为与边界条件。
"""Route-level tests for Steam login session handling (no live Steam calls)."""

from __future__ import annotations

import pytest

from app import create_app
from services import steam_api, steam_auth, sync_service
from services.sync_service import SyncResult

STEAM_ID64 = "76561198000000000"
CLAIMED_ID = f"https://steamcommunity.com/openid/id/{STEAM_ID64}"


@pytest.fixture()
def client(monkeypatch):
    # Pin a stable key; create_app reads it at creation time, so this must
    # really take effect (asserted below and in
    # test_secret_key_is_read_at_app_creation).
    monkeypatch.setenv("FLASK_SECRET_KEY", "test-secret-key")
    app = create_app()
    app.config["TESTING"] = True
    assert app.secret_key == "test-secret-key"
    return app.test_client()


def test_secret_key_is_read_at_app_creation(monkeypatch):
    monkeypatch.setenv("FLASK_SECRET_KEY", "a-different-key")
    assert create_app().secret_key == "a-different-key"


def test_placeholder_secret_falls_back_to_random(monkeypatch):
    monkeypatch.setenv("FLASK_SECRET_KEY", "REPLACE_ME")
    key = create_app().secret_key
    assert key != "REPLACE_ME"
    assert len(key) == 64


def test_login_redirects_to_steam_and_stores_nonce(client):
    response = client.get("/auth/steam/login")
    assert response.status_code == 302
    location = response.headers["Location"]
    assert location.startswith("https://steamcommunity.com/openid/login?")

    with client.session_transaction() as sess:
        assert sess["openid_nonce"]
        assert STEAM_ID64 not in sess  # no identity yet


def test_login_rejects_external_next_path(client):
    response = client.get("/auth/steam/login?next=https://evil.example/")
    location = response.headers["Location"]
    # The unsafe next must be dropped, not embedded into return_to.
    assert "evil.example" not in location


def test_callback_without_session_state_fails_friendly(client):
    response = client.get("/auth/steam/callback?state=forged&openid.mode=id_res")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/library")
    notice = client.get("/api/auth/me").get_json()["notice"]
    assert notice["ok"] is False
    assert notice["key"] == "login.error_state"


def test_callback_success_syncs_and_stores_profile(client, monkeypatch):
    # Start a login so the session holds a nonce/return_to pair.
    client.get("/auth/steam/login")
    with client.session_transaction() as sess:
        nonce = sess["openid_nonce"]
        return_to = sess["openid_return_to"]

    monkeypatch.setattr(
        steam_auth,
        "verify_callback",
        lambda args, rt, n: STEAM_ID64,
    )
    monkeypatch.setattr(
        steam_api,
        "fetch_player_summary",
        lambda sid: steam_api.PlayerSummary(
            steam_id64=sid,
            persona_name="TestPlayer",
            avatar_url="https://avatars.example/a.jpg",
            profile_url="https://steamcommunity.com/id/testplayer/",
            community_visibility_state=3,
        ),
    )
    monkeypatch.setattr(
        sync_service,
        "sync_steam_library",
        lambda steam_id64=None: SyncResult(
            status="success", fetched_count=6, created_count=2, updated_count=4
        ),
    )

    response = client.get(
        f"/auth/steam/callback?state={nonce}&openid.mode=id_res"
        f"&openid.return_to={return_to}&openid.claimed_id={CLAIMED_ID}"
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/library")

    me = client.get("/api/auth/me").get_json()
    assert me["authenticated"] is True
    assert me["persona_name"] == "TestPlayer"
    assert me["notice"]["ok"] is True


def test_callback_sync_failure_keeps_login(client, monkeypatch):
    client.get("/auth/steam/login")
    with client.session_transaction() as sess:
        nonce = sess["openid_nonce"]

    monkeypatch.setattr(steam_auth, "verify_callback", lambda *a: STEAM_ID64)
    monkeypatch.setattr(
        steam_api,
        "fetch_player_summary",
        lambda sid: steam_api.PlayerSummary(
            steam_id64=sid,
            persona_name="TestPlayer",
            avatar_url=None,
            profile_url=None,
            community_visibility_state=3,
        ),
    )
    monkeypatch.setattr(
        sync_service,
        "sync_steam_library",
        lambda steam_id64=None: SyncResult(
            status="failed", message="any wording", error_code="privacy"
        ),
    )

    client.get(f"/auth/steam/callback?state={nonce}&openid.mode=id_res")
    me = client.get("/api/auth/me").get_json()
    assert me["authenticated"] is True
    assert me["notice"]["ok"] is False
    # The notice follows the structured code, not the message wording.
    assert me["notice"]["key"] == "login.error_privacy"


def test_sync_error_code_maps_config():
    from services import steam_api as api

    assert sync_service._classify_sync_error(
        api.SteamConfigError("whatever")
    ) == "config"
    assert sync_service._classify_sync_error(
        api.SteamAuthError("hidden")
    ) == "privacy"
    assert sync_service._classify_sync_error(
        api.SteamAPIKeyRejectedError("rejected")
    ) == "api_key_rejected"
    assert sync_service._classify_sync_error(
        api.SteamNetworkError("timeout")
    ) == "other"


def test_callback_reports_rejected_api_key_without_exposing_it(client, monkeypatch):
    client.get("/auth/steam/login")
    with client.session_transaction() as sess:
        nonce = sess["openid_nonce"]

    monkeypatch.setattr(steam_auth, "verify_callback", lambda *a: STEAM_ID64)
    monkeypatch.setattr(
        steam_api, "fetch_player_summary",
        lambda sid: steam_api.PlayerSummary(sid, "Player", None, None, 3),
    )
    monkeypatch.setattr(steam_api.Config, "STEAM_API_KEY", "mock-secret")
    monkeypatch.setattr(
        steam_api.requests, "get",
        lambda *a, **kw: type("Response", (), {"status_code": 401})(),
    )
    monkeypatch.setattr(sync_service, "_record_running_log", lambda: 1)
    monkeypatch.setattr(sync_service, "_safe_finish_log", lambda *args: None)

    response = client.get(f"/auth/steam/callback?state={nonce}&openid.mode=id_res")
    me = client.get("/api/auth/me").get_json()
    assert response.status_code == 302
    assert me["authenticated"] is True
    assert me["notice"]["key"] == "login.error_api_key_rejected"
    assert "mock-secret" not in str(me)


def test_callback_verification_failure_does_not_log_in(client, monkeypatch):
    client.get("/auth/steam/login")
    with client.session_transaction() as sess:
        nonce = sess["openid_nonce"]

    def boom(*args, **kwargs):
        raise steam_auth.SteamOpenIDError("bad signature")

    monkeypatch.setattr(steam_auth, "verify_callback", boom)
    client.get(f"/auth/steam/callback?state={nonce}&openid.mode=id_res")

    assert client.get("/api/auth/me").get_json()["authenticated"] is False


def test_logout_clears_session(client):
    client.get("/auth/steam/login")
    with client.session_transaction() as sess:
        sess["steam_user"] = {"steam_id64": STEAM_ID64, "persona_name": "TestPlayer"}

    response = client.post("/auth/logout")
    assert response.status_code == 200
    assert response.get_json() == {"authenticated": False}
    assert client.get("/api/auth/me").get_json()["authenticated"] is False


def test_me_reports_fallback_without_login(client, monkeypatch):
    monkeypatch.setattr(steam_api.Config, "STEAM_ID64", STEAM_ID64, raising=False)
    body = client.get("/api/auth/me").get_json()
    assert body["authenticated"] is False
    assert body["configured_fallback"] is True


def test_me_never_leaks_credentials(client, monkeypatch):
    monkeypatch.setattr(steam_api.Config, "STEAM_API_KEY", "super-secret-api-key", raising=False)
    client.get("/auth/steam/login")
    with client.session_transaction() as sess:
        sess["steam_user"] = {"steam_id64": STEAM_ID64, "persona_name": "TestPlayer"}

    body = client.get("/api/auth/me").get_data(as_text=True)
    assert "super-secret-api-key" not in body


def test_sync_route_exposes_error_code(client, monkeypatch):
    monkeypatch.setattr(
        sync_service,
        "sync_steam_library",
        lambda steam_id64=None: SyncResult(
            status="failed", message="x", error_code="privacy"
        ),
    )
    with client.session_transaction() as sess:
        sess["steam_user"] = {"steam_id64": STEAM_ID64}

    body = client.post("/api/steam/sync").get_json()
    assert body["status"] == "failed"
    assert body["error_code"] == "privacy"


def test_me_treats_placeholder_id_as_unconfigured(client, monkeypatch):
    monkeypatch.setattr(steam_api.Config, "STEAM_ID64", "REPLACE_ME", raising=False)
    body = client.get("/api/auth/me").get_json()
    assert body["configured_fallback"] is False


def test_callback_redirects_to_safe_next(client, monkeypatch):
    client.get("/auth/steam/login?next=/analytics")
    with client.session_transaction() as sess:
        nonce = sess["openid_nonce"]

    monkeypatch.setattr(steam_auth, "verify_callback", lambda *a: STEAM_ID64)
    monkeypatch.setattr(
        steam_api,
        "fetch_player_summary",
        lambda sid: steam_api.PlayerSummary(
            steam_id64=sid, persona_name="P", avatar_url=None,
            profile_url=None, community_visibility_state=3,
        ),
    )
    monkeypatch.setattr(
        sync_service,
        "sync_steam_library",
        lambda steam_id64=None: SyncResult(status="success", fetched_count=1),
    )
    response = client.get(
        f"/auth/steam/callback?state={nonce}&next=/analytics&openid.mode=id_res"
    )
    assert response.headers["Location"].endswith("/analytics")


def test_callback_drops_unsafe_next(client, monkeypatch):
    client.get("/auth/steam/login")
    with client.session_transaction() as sess:
        nonce = sess["openid_nonce"]

    monkeypatch.setattr(steam_auth, "verify_callback", lambda *a: STEAM_ID64)
    monkeypatch.setattr(
        steam_api,
        "fetch_player_summary",
        lambda sid: steam_api.PlayerSummary(
            steam_id64=sid, persona_name="P", avatar_url=None,
            profile_url=None, community_visibility_state=3,
        ),
    )
    monkeypatch.setattr(
        sync_service, "sync_steam_library",
        lambda steam_id64=None: SyncResult(status="success", fetched_count=1),
    )
    response = client.get(
        f"/auth/steam/callback?state={nonce}&next=/\\evil.com&openid.mode=id_res"
    )
    assert response.headers["Location"].endswith("/library")


def test_safe_next_rejects_backslash_and_control_chars():
    from routes.auth import _safe_next

    assert _safe_next("/\\evil.com") == ""
    assert _safe_next("/a\x01b") == ""
    assert _safe_next("//evil.com") == ""
    assert _safe_next("https://evil.com") == ""
    assert _safe_next("/analytics") == "/analytics"


def test_callback_config_error_keeps_guest_and_reports_profile_config(client, monkeypatch):
    client.get("/auth/steam/login")
    with client.session_transaction() as sess:
        nonce = sess["openid_nonce"]

    monkeypatch.setattr(steam_auth, "verify_callback", lambda *a: STEAM_ID64)

    def no_key(sid):
        raise steam_api.SteamConfigError("Steam API key is not configured")

    monkeypatch.setattr(steam_api, "fetch_player_summary", no_key)

    client.get(f"/auth/steam/callback?state={nonce}&openid.mode=id_res")
    me = client.get("/api/auth/me").get_json()
    assert me["authenticated"] is False
    assert me["notice"]["key"] == "login.error_profile_config"

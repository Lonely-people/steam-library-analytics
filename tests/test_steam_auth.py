# 使用测试数据验证 steam auth 相关行为与边界条件。
"""Tests for the Steam OpenID adapter and login routes.

All payloads are SIMULATED fixtures; ``requests`` calls are monkeypatched so
no real Steam or OpenID request is made here.
"""

import json
from pathlib import Path

import pytest

from services import steam_api, steam_auth

FIXTURES = Path(__file__).parent / "fixtures"

STEAM_ID64 = "76561198000000000"
CLAIMED_ID = f"https://steamcommunity.com/openid/id/{STEAM_ID64}"
RETURN_TO = "http://127.0.0.1:5000/auth/steam/callback?state=nonce-abc"


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class FakeOpenIDResponse:
    def __init__(self, status_code: int, text: str):
        self.status_code = status_code
        self.text = text


def callback_args(**overrides) -> dict[str, str]:
    args = {
        "openid.mode": "id_res",
        "openid.return_to": RETURN_TO,
        "openid.claimed_id": CLAIMED_ID,
        "openid.identity": CLAIMED_ID,
        "openid.signed": "signed,mode,return_to,claimed_id,identity",
        "openid.sig": "deadbeef",
        "openid.nonce": "nonce-abc",
        "state": "nonce-abc",
    }
    args.update(overrides)
    return args


# --- URL construction -------------------------------------------------------


def test_build_login_url_targets_steam_openid():
    url = steam_auth.build_login_url(RETURN_TO, "http://127.0.0.1:5000", "nonce-abc")
    assert url.startswith("https://steamcommunity.com/openid/login?")
    assert "openid.mode=checkid_setup" in url
    assert "openid.realm=http%3A%2F%2F127.0.0.1%3A5000" in url
    assert "openid.return_to=" in url


def test_build_return_to_embeds_nonce_and_next():
    url = steam_auth.build_return_to("http://127.0.0.1:5000/", "nonce-abc", "/library")
    assert url.startswith("http://127.0.0.1:5000/auth/steam/callback?")
    assert "state=nonce-abc" in url
    assert "next=%2Flibrary" in url


# --- callback verification --------------------------------------------------


def test_verify_returns_steam_id_on_valid_signature(monkeypatch):
    monkeypatch.setattr(
        steam_auth.requests,
        "post",
        lambda *a, **kw: FakeOpenIDResponse(200, "ns:http://specs.openid.net/auth/2.0\nis_valid:true\n"),
    )
    assert steam_auth.verify_callback(callback_args(), RETURN_TO, "nonce-abc") == STEAM_ID64


def test_verify_rejects_non_matching_return_to(monkeypatch):
    with pytest.raises(steam_auth.SteamOpenIDError):
        steam_auth.verify_callback(
            callback_args(**{"openid.return_to": "http://evil.example/cb"}),
            RETURN_TO,
            "nonce-abc",
        )


def test_verify_rejects_tampered_nonce(monkeypatch):
    with pytest.raises(steam_auth.SteamOpenIDError):
        steam_auth.verify_callback(
            callback_args(**{"openid.nonce": "attacker"}), RETURN_TO, "nonce-abc"
        )


def test_verify_rejects_invalid_mode(monkeypatch):
    with pytest.raises(steam_auth.SteamOpenIDError):
        steam_auth.verify_callback(
            callback_args(**{"openid.mode": "cancel"}), RETURN_TO, "nonce-abc"
        )


def test_verify_rejects_unexpected_claimed_id(monkeypatch):
    with pytest.raises(steam_auth.SteamOpenIDError):
        steam_auth.verify_callback(
            callback_args(
                **{"openid.claimed_id": "https://evil.example/openid/id/12345678901234567"}
            ),
            RETURN_TO,
            "nonce-abc",
        )


def test_verify_rejects_short_steam_id(monkeypatch):
    with pytest.raises(steam_auth.SteamOpenIDError):
        steam_auth.verify_callback(
            callback_args(
                **{"openid.claimed_id": "https://steamcommunity.com/openid/id/123"}
            ),
            RETURN_TO,
            "nonce-abc",
        )


def test_verify_rejects_when_steam_says_invalid(monkeypatch):
    monkeypatch.setattr(
        steam_auth.requests,
        "post",
        lambda *a, **kw: FakeOpenIDResponse(200, "is_valid:false\n"),
    )
    with pytest.raises(steam_auth.SteamOpenIDError):
        steam_auth.verify_callback(callback_args(), RETURN_TO, "nonce-abc")


def test_verify_rejects_non_200(monkeypatch):
    monkeypatch.setattr(
        steam_auth.requests, "post", lambda *a, **kw: FakeOpenIDResponse(500, "is_valid:true\n")
    )
    with pytest.raises(steam_auth.SteamOpenIDError):
        steam_auth.verify_callback(callback_args(), RETURN_TO, "nonce-abc")


# --- player summary ---------------------------------------------------------


def test_parse_player_summary_reads_public_fields():
    summary = steam_api.parse_player_summary(
        load_fixture("steam_player_summaries.json"), STEAM_ID64
    )
    assert summary.steam_id64 == STEAM_ID64
    assert summary.persona_name == "TestPlayer"
    assert summary.avatar_url.endswith("test_avatar_full.jpg")
    assert summary.profile_url.startswith("https://steamcommunity.com/id/")


def test_parse_player_summary_rejects_empty_players():
    with pytest.raises(steam_api.SteamResponseError):
        steam_api.parse_player_summary({"response": {"players": []}}, STEAM_ID64)


def test_parse_player_summary_rejects_mismatched_id():
    payload = load_fixture("steam_player_summaries.json")
    payload["response"]["players"][0]["steamid"] = "76561198000000001"
    with pytest.raises(steam_api.SteamResponseError):
        steam_api.parse_player_summary(payload, STEAM_ID64)


def test_fetch_player_summary_needs_api_key(monkeypatch):
    monkeypatch.setattr(steam_api.Config, "STEAM_API_KEY", "", raising=False)
    with pytest.raises(steam_api.SteamConfigError):
        steam_api.fetch_player_summary(STEAM_ID64)


# --- session-based SteamID selection ---------------------------------------


def test_fetch_owned_games_prefers_explicit_steam_id(monkeypatch):
    monkeypatch.setattr(steam_api.Config, "STEAM_API_KEY", "test-key", raising=False)
    monkeypatch.setattr(steam_api.Config, "STEAM_ID64", "76561198000000099", raising=False)

    captured = {}

    def capture(url, params=None, timeout=None):
        captured.update(params)
        return type(
            "R",
            (),
            {"status_code": 200, "json": lambda self: {"response": {"games": [], "game_count": 0}}},
        )()

    monkeypatch.setattr(steam_api.requests, "get", capture)
    steam_api.fetch_owned_games(steam_id64="76561198000000000")
    assert captured["steamid"] == "76561198000000000"


def test_fetch_owned_games_falls_back_to_config(monkeypatch):
    monkeypatch.setattr(steam_api.Config, "STEAM_API_KEY", "test-key", raising=False)
    monkeypatch.setattr(steam_api.Config, "STEAM_ID64", "76561198000000099", raising=False)

    captured = {}

    def capture(url, params=None, timeout=None):
        captured.update(params)
        return type(
            "R",
            (),
            {"status_code": 200, "json": lambda self: {"response": {"games": [], "game_count": 0}}},
        )()

    monkeypatch.setattr(steam_api.requests, "get", capture)
    steam_api.fetch_owned_games()
    assert captured["steamid"] == "76561198000000099"


def test_verify_rejects_empty_expected_return_to(monkeypatch):
    # Defense in depth: no caller may skip the return_to check.
    monkeypatch.setattr(
        steam_auth.requests,
        "post",
        lambda *a, **kw: FakeOpenIDResponse(200, "is_valid:true\n"),
    )
    with pytest.raises(steam_auth.SteamOpenIDError):
        steam_auth.verify_callback(callback_args(), "", "nonce-abc")


def test_verify_rejects_assertion_missing_signed_identity(monkeypatch):
    # Defense in depth: identity/claimed_id/return_to must be in openid.signed.
    monkeypatch.setattr(
        steam_auth.requests,
        "post",
        lambda *a, **kw: FakeOpenIDResponse(200, "is_valid:true\n"),
    )
    args = callback_args(**{"openid.signed": "signed,mode,return_to"})
    with pytest.raises(steam_auth.SteamOpenIDError):
        steam_auth.verify_callback(args, RETURN_TO, "nonce-abc")

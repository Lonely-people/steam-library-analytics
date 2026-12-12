# 使用测试数据验证 steam achievements 相关行为与边界条件。
"""Tests for GetPlayerAchievements parsing, batch sync, and HTTP routes.

All payloads and API responses are SIMULATED; no live Steam calls are made.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app import create_app
from services import game_service, steam_api, sync_service
from services.steam_api import (
    PlayerAchievements,
    SteamAPIKeyRejectedError,
    SteamAuthError,
    SteamConfigError,
    SteamNetworkError,
    SteamRateLimitError,
    SteamResponseError,
)

FIXTURES = Path(__file__).parent / "fixtures"


def load_achievements_fixture() -> dict:
    return json.loads((FIXTURES / "steam_player_achievements.json").read_text(encoding="utf-8"))


# --- parsing & HTTP adapter ------------------------------------------------


def test_achievement_fixture_is_marked_simulated():
    payload = load_achievements_fixture()
    assert "SIMULATED" in payload["_fixture_note"]


def test_parse_player_achievements_counts_unlocked_and_total():
    payload = load_achievements_fixture()["with_achievements"]
    result = steam_api.parse_player_achievements(12345, payload)
    assert result == PlayerAchievements(appid=12345, unlocked=2, total=3, has_achievements=True)


def test_parse_player_achievements_no_stats_returns_zero_zero():
    payload = load_achievements_fixture()["no_stats"]
    result = steam_api.parse_player_achievements(440, payload)
    assert result == PlayerAchievements(appid=440, unlocked=0, total=0, has_achievements=False)


def test_parse_player_achievements_empty_or_missing_list_is_no_achievements():
    for raw in (None, []):
        payload = {"playerstats": {"success": True, "achievements": raw}}
        result = steam_api.parse_player_achievements(10, payload)
        assert result == PlayerAchievements(appid=10, unlocked=0, total=0, has_achievements=False)


def test_parse_player_achievements_private_profile_raises_auth_error():
    payload = load_achievements_fixture()["private_profile"]
    with pytest.raises(SteamAuthError):
        steam_api.parse_player_achievements(730, payload)


def test_parse_player_achievements_rejects_malformed_items():
    with pytest.raises(SteamResponseError):
        steam_api.parse_player_achievements(1, {})
    with pytest.raises(SteamResponseError):
        steam_api.parse_player_achievements(1, {"playerstats": {"success": True, "achievements": "bad"}})
    with pytest.raises(SteamResponseError):
        steam_api.parse_player_achievements(
            1, {"playerstats": {"success": True, "achievements": [{"achieved": 9}]}}
        )


def test_fetch_player_achievements_handles_400_no_stats_and_errors(monkeypatch):
    monkeypatch.setattr(steam_api.Config, "STEAM_API_KEY", "secret-key", raising=False)
    monkeypatch.setattr(steam_api.Config, "STEAM_ID64", "76561198000000000", raising=False)
    fixture = load_achievements_fixture()

    class FakeResp:
        def __init__(self, status_code, payload=None, text=""):
            self.status_code = status_code
            self._payload = payload
            self.text = text

        def json(self):
            if self._payload is None:
                raise ValueError("not json")
            return self._payload

    monkeypatch.setattr(
        steam_api.requests, "get", lambda *a, **kw: FakeResp(400, fixture["no_stats"])
    )
    assert steam_api.fetch_player_achievements(440) == PlayerAchievements(
        appid=440, unlocked=0, total=0, has_achievements=False
    )

    monkeypatch.setattr(
        steam_api.requests,
        "get",
        lambda *a, **kw: FakeResp(403, None, text="Profile is not public"),
    )
    with pytest.raises(SteamAuthError):
        steam_api.fetch_player_achievements(440)

    monkeypatch.setattr(steam_api.requests, "get", lambda *a, **kw: FakeResp(401, {}))
    with pytest.raises(SteamAPIKeyRejectedError) as exc:
        steam_api.fetch_player_achievements(440)
    assert "secret-key" not in str(exc.value)

    monkeypatch.setattr(steam_api.requests, "get", lambda *a, **kw: FakeResp(429, {}))
    with pytest.raises(SteamRateLimitError):
        steam_api.fetch_player_achievements(440)


# --- batch sync orchestration ----------------------------------------------


def test_achievement_sql_excludes_unplayed_zero_achievement_and_on_conflict():
    sql, params = sync_service._achievement_candidate_sql({10, 20})
    rem_sql, rem_params = sync_service._achievement_remaining_sql(set())
    for statement in (sql, rem_sql, sync_service.UPDATE_ACHIEVEMENTS_SQL):
        assert "ON CONFLICT" not in statement
    assert "COALESCE(e.play_minutes, 0) > 0" in sql
    assert "COALESCE(e.achievements_total, -1) <> 0" in sql
    assert "g.source = 'steam'" in sql
    assert "COALESCE(e.is_hidden, FALSE) = FALSE" in sql
    assert "g.steam_appid NOT IN (%s, %s)" in sql
    assert params == [10, 20]
    assert rem_params == []


def test_sync_achievements_writes_counts_and_no_achievements(monkeypatch):
    monkeypatch.setattr(
        sync_service, "_achievement_candidates", lambda limit, skip: [(1, 100), (2, 200)]
    )
    monkeypatch.setattr(sync_service, "_count_achievement_remaining", lambda skip: 3)

    written = []
    monkeypatch.setattr(
        sync_service,
        "_apply_player_achievements",
        lambda game_id, ach: written.append((game_id, ach.unlocked, ach.total)),
    )

    def fake_fetch(appid, steam_id64=None):
        if appid == 100:
            return PlayerAchievements(appid=100, unlocked=5, total=20, has_achievements=True)
        return PlayerAchievements(appid=200, unlocked=0, total=0, has_achievements=False)

    monkeypatch.setattr(steam_api, "fetch_player_achievements", fake_fetch)

    result = sync_service.sync_steam_achievements(steam_id64="76561198000000000", limit=10, pause_seconds=0)
    assert result.processed == 2
    assert result.updated == 1
    assert result.no_achievements == 1
    assert result.failed == 0
    assert result.remaining == 3
    assert result.done_appids == [100, 200]
    assert written == [(1, 5, 20), (2, 0, 0)]


def test_sync_achievements_stops_on_429_and_keeps_progress(monkeypatch):
    monkeypatch.setattr(
        sync_service,
        "_achievement_candidates",
        lambda limit, skip: [(1, 100), (2, 200), (3, 300)],
    )
    monkeypatch.setattr(sync_service, "_count_achievement_remaining", lambda skip: 2)
    monkeypatch.setattr(sync_service, "_apply_player_achievements", lambda game_id, ach: None)

    def fake_fetch(appid, steam_id64=None):
        if appid == 200:
            raise SteamRateLimitError("429")
        return PlayerAchievements(appid=appid, unlocked=1, total=5, has_achievements=True)

    monkeypatch.setattr(steam_api, "fetch_player_achievements", fake_fetch)

    result = sync_service.sync_steam_achievements(steam_id64="76561198000000000", limit=3, pause_seconds=0)
    assert result.rate_limited is True
    assert result.error_code == "rate_limited"
    assert result.updated == 1
    assert result.done_appids == [100]
    assert result.remaining == 2


@pytest.mark.parametrize(
    "exc_cls, expected_code",
    [
        (SteamConfigError, "config"),
        (SteamAPIKeyRejectedError, "api_key_rejected"),
        (SteamAuthError, "privacy"),
    ],
)
def test_sync_achievements_stops_immediately_on_auth_or_config_error(
    monkeypatch, exc_cls, expected_code
):
    monkeypatch.setattr(
        sync_service, "_achievement_candidates", lambda limit, skip: [(1, 100), (2, 200)]
    )
    monkeypatch.setattr(sync_service, "_count_achievement_remaining", lambda skip: 2)
    called = []

    def fake_fetch(appid, steam_id64=None):
        called.append(appid)
        raise exc_cls("blocked")

    monkeypatch.setattr(steam_api, "fetch_player_achievements", fake_fetch)
    result = sync_service.sync_steam_achievements(steam_id64="76561198000000000", limit=2, pause_seconds=0)
    assert result.error_code == expected_code
    assert result.message == "blocked"
    assert called == [100]


def test_sync_achievements_continues_past_single_network_failure(monkeypatch):
    monkeypatch.setattr(
        sync_service, "_achievement_candidates", lambda limit, skip: [(1, 100), (2, 200)]
    )
    monkeypatch.setattr(sync_service, "_count_achievement_remaining", lambda skip: 0)
    monkeypatch.setattr(sync_service, "_apply_player_achievements", lambda game_id, ach: None)

    def fake_fetch(appid, steam_id64=None):
        if appid == 100:
            raise SteamNetworkError("timeout")
        return PlayerAchievements(appid=200, unlocked=2, total=4, has_achievements=True)

    monkeypatch.setattr(steam_api, "fetch_player_achievements", fake_fetch)
    result = sync_service.sync_steam_achievements(steam_id64="76561198000000000", limit=2, pause_seconds=0)
    assert result.failed == 1
    assert result.updated == 1
    assert result.done_appids == [100, 200]
    assert result.failed_appids == [100]


def test_sync_achievements_stops_on_db_write_error(monkeypatch):
    import psycopg2

    monkeypatch.setattr(
        sync_service, "_achievement_candidates", lambda limit, skip: [(1, 100), (2, 200)]
    )
    fetched = []

    def fake_fetch(appid, steam_id64=None):
        fetched.append(appid)
        return PlayerAchievements(appid=appid, unlocked=1, total=2, has_achievements=True)

    monkeypatch.setattr(steam_api, "fetch_player_achievements", fake_fetch)

    def boom(game_id, ach):
        raise psycopg2.Error("db gone")

    monkeypatch.setattr(sync_service, "_apply_player_achievements", boom)
    result = sync_service.sync_steam_achievements(steam_id64="76561198000000000", limit=2, pause_seconds=0)
    assert result.db_error is True
    assert result.remaining == -1
    assert fetched == [100]


# --- routes ----------------------------------------------------------------


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("FLASK_SECRET_KEY", "test-secret-key")
    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()


def test_achievements_route_requires_steam_id_when_unconfigured(client, monkeypatch):
    monkeypatch.setattr(steam_api.Config, "STEAM_ID64", "", raising=False)
    response = client.post("/api/steam/achievements", json={"limit": 10})
    assert response.status_code == 400


def test_achievements_route_uses_session_or_fallback_and_validates_body(client, monkeypatch):
    captured = {}

    def fake_sync(steam_id64=None, limit=10, skip_appids=None):
        captured["steam_id64"] = steam_id64
        captured["limit"] = limit
        captured["skip"] = skip_appids
        return sync_service.AchievementSyncResult(
            processed=2, updated=1, no_achievements=1, remaining=0, done_appids=[10, 20], failed_appids=[]
        )

    monkeypatch.setattr(sync_service, "sync_steam_achievements", fake_sync)
    monkeypatch.setattr(steam_api.Config, "STEAM_ID64", "76561198000000001", raising=False)

    bad = client.post("/api/steam/achievements", data="[1]", content_type="application/json")
    assert bad.status_code == 400

    res = client.post(
        "/api/steam/achievements",
        json={"limit": 5, "skip_appids": ["10", True, -1, "bad"]},
    )
    assert res.status_code == 200
    assert captured["steam_id64"] == "76561198000000001"
    assert captured["limit"] == 5
    assert captured["skip"] == {10}
    assert res.get_json()["updated"] == 1
    assert res.get_json()["no_achievements"] == 1

    with client.session_transaction() as session:
        session["steam_user"] = {"steam_id64": "76561198000000099"}
    res2 = client.post("/api/steam/achievements", json={})
    assert res2.status_code == 200
    assert captured["steam_id64"] == "76561198000000099"


def test_games_api_drops_completion_and_exposes_achievements(client, monkeypatch):
    import inspect

    assert "completion_status" not in inspect.signature(game_service.list_games).parameters
    sample = game_service.GameRecord(
        game_id=1,
        steam_appid=440,
        game_name="TF2",
        developer="Valve",
        image_url=None,
        is_free_to_play=True,
        source="steam",
        play_minutes=120,
        acquisition_type="free_to_play",
        achievements_unlocked=10,
        achievements_total=520,
        achievements_synced_at="2026-12-03T16:00:00",
        purchase_records_complete=True,
        is_hidden=False,
        purchase_count=0,
        genres=(),
    )
    monkeypatch.setattr(game_service, "list_games", lambda **kw: ([sample], 1))
    res = client.get("/api/games")
    assert res.status_code == 200
    item = res.get_json()["items"][0]
    assert item["achievements_unlocked"] == 10
    assert item["achievements_total"] == 520
    assert item["achievements_synced_at"] == "2026-12-03T16:00:00"
    assert "completion_status" not in item
    assert "progress_percent" not in item

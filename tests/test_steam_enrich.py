# 使用测试数据验证 steam enrich 相关行为与边界条件。
"""Tests for store appdetails parsing and the enrichment batch orchestration."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app import create_app
from services import steam_api, sync_service
from services.steam_api import AppDetails, SteamRateLimitError, StoreGenre

FIXTURES = Path(__file__).parent / "fixtures"


def load_details() -> dict:
    return json.loads((FIXTURES / "steam_appdetails.json").read_text(encoding="utf-8"))


# --- parsing ---------------------------------------------------------------


def test_parse_app_details_reads_developer_free_flag_and_genres():
    details = steam_api.parse_app_details(730, load_details())
    assert details.available is True
    assert details.developer == "Valve"
    assert details.is_free_to_play is True
    names = {(g.steam_genre_id, g.name_zh, g.name_en) for g in details.genres}
    assert ("1", "动作", "Action") in names
    assert ("37", "免费开玩", "Free to Play") in names


def test_parse_app_details_marks_delisted_as_unavailable():
    details = steam_api.parse_app_details(999999, load_details())
    assert details.available is False
    assert details.genres == []
    assert details.developer is None


def test_parse_app_details_joins_multiple_developers_and_truncates():
    payload = {
        "5": {
            "success": True,
            "data": {
                "developers": ["A", "B", "C"],
                "is_free": False,
                "genres": [{"id": "23", "description": "Indie"}],
            },
        }
    }
    details = steam_api.parse_app_details(5, payload)
    assert details.developer == "A, B, C"
    assert details.is_free_to_play is False
    assert details.genres[0].name_zh == "独立"


def test_unknown_genre_uses_english_in_both_fields_when_local_label_is_blank():
    payload = {
        "7": {
            "success": True,
            "data": {"developers": ["X"], "is_free": True, "genres": [{"id": "9999", "description": " "}]},
        }
    }
    english = {
        "7": {"success": True, "data": {"genres": [{"id": "9999", "description": "Weird Genre"}]}}
    }
    details = steam_api.parse_app_details(7, payload, english)
    assert details.genres[0].steam_genre_id == "9999"
    assert details.genres[0].name_en == "Weird Genre"
    assert details.genres[0].name_zh == "Weird Genre"


def test_unknown_genre_without_any_label_is_dropped():
    payload = {
        "8": {
            "success": True,
            "data": {"developers": [], "is_free": False, "genres": [{"id": "9999"}]},
        }
    }
    assert steam_api.parse_app_details(8, payload).genres == []


def test_unknown_genre_names_are_truncated_to_column_width():
    payload = {
        "9": {
            "success": True,
            "data": {"developers": [], "is_free": False, "genres": [{"id": "9999", "description": "题" * 100}]},
        }
    }
    english = {"9": {"success": True, "data": {"genres": [{"id": "9999", "description": "G" * 100}]}}}
    genre = steam_api.parse_app_details(9, payload, english).genres[0]
    assert len(genre.name_zh) == 64 and len(genre.name_en) == 64


def test_fetch_app_details_maps_429_to_rate_limit_error(monkeypatch):
    monkeypatch.setattr(
        steam_api.requests,
        "get",
        lambda *a, **kw: type("R", (), {"status_code": 429, "json": lambda self: {}})(),
    )
    with pytest.raises(SteamRateLimitError):
        steam_api.fetch_app_details(730)


def test_fetch_app_details_makes_english_request_only_for_unknown_genres(monkeypatch):
    calls = []
    payload = {
        "1": {"success": True, "data": {"developers": ["V"], "is_free": True,
                                        "genres": [{"id": "1", "description": "动作"}]}},
    }

    def fake_get(url, params=None, timeout=None):
        calls.append(params["l"])
        return type("R", (), {"status_code": 200, "json": lambda self: payload})()

    monkeypatch.setattr(steam_api.requests, "get", fake_get)
    steam_api.fetch_app_details(1)
    assert calls == ["schinese"]


def test_unknown_genre_triggers_english_request_and_becomes_bilingual(monkeypatch):
    calls = []
    local = {
        "2": {"success": True, "data": {"developers": ["V"], "is_free": True,
                                        "genres": [{"id": "9999", "description": "未知题材"}]}},
    }
    english = {
        "2": {"success": True, "data": {"genres": [{"id": "9999", "description": "Weird Genre"}]}},
    }

    def fake_get(url, params=None, timeout=None):
        calls.append(params["l"])
        return type(
            "R", (), {"status_code": 200, "json": lambda self: local if params["l"] == "schinese" else english}
        )()

    monkeypatch.setattr(steam_api.requests, "get", fake_get)
    details = steam_api.fetch_app_details(2)
    assert calls == ["schinese", "english"]
    assert details.genres[0].name_zh == "未知题材"
    assert details.genres[0].name_en == "Weird Genre"


@pytest.mark.parametrize("english_status", [200, 429, 500])
def test_unknown_genre_keeps_store_label_when_english_is_unavailable(monkeypatch, english_status):
    local = {
        "3": {"success": True, "data": {"genres": [
            {"id": "1", "description": "动作"},
            {"id": "9999", "description": "  未知题材  "},
        ]}},
    }

    def fake_get(url, params=None, timeout=None):
        if params["l"] == "english":
            missing_label = {"3": {"success": True, "data": {"genres": []}}}
            return type("R", (), {"status_code": english_status, "json": lambda self: missing_label})()
        return type("R", (), {"status_code": 200, "json": lambda self: local})()

    monkeypatch.setattr(steam_api.requests, "get", fake_get)
    if english_status == 429:
        with pytest.raises(SteamRateLimitError):
            steam_api.fetch_app_details(3)
        return

    details = steam_api.fetch_app_details(3)
    assert details.genres == [
        StoreGenre("1", "动作", "Action"),
        StoreGenre("9999", "未知题材", "未知题材"),
    ]


# --- batch orchestration ---------------------------------------------------


def _details(appid: int, *, available: bool = True) -> AppDetails:
    return AppDetails(
        appid=appid,
        developer="Dev",
        is_free_to_play=False,
        genres=[StoreGenre("1", "动作", "Action")],
        available=available,
    )


def test_enrich_stops_on_rate_limit_and_keeps_progress(monkeypatch):
    monkeypatch.setattr(
        sync_service, "_enrich_candidates", lambda limit, skip: [(1, 100), (2, 200), (3, 300)]
    )
    monkeypatch.setattr(sync_service, "_count_remaining", lambda skip: 7)
    monkeypatch.setattr(
        sync_service, "_apply_app_details", lambda game_id, details: 1
    )

    def fake_fetch(appid):
        if appid == 200:
            raise SteamRateLimitError("429")
        return _details(appid)

    monkeypatch.setattr(steam_api, "fetch_app_details", fake_fetch)

    result = sync_service.enrich_steam_metadata(limit=3, pause_seconds=0)
    assert result.rate_limited is True
    assert result.enriched == 1  # only appid 100 was written before the stop
    assert result.remaining == 7


def test_enrich_skips_unavailable_appids(monkeypatch):
    monkeypatch.setattr(sync_service, "_enrich_candidates", lambda limit, skip: [(1, 100), (2, 200)])
    monkeypatch.setattr(sync_service, "_count_remaining", lambda skip: 0)
    monkeypatch.setattr(sync_service, "_apply_app_details", lambda game_id, details: 1)
    monkeypatch.setattr(
        steam_api, "fetch_app_details", lambda appid: _details(appid, available=appid == 100)
    )

    result = sync_service.enrich_steam_metadata(limit=2, pause_seconds=0)
    assert result.enriched == 1
    assert result.skipped_appids == [200]


def test_enrich_skips_game_with_no_usable_genres(monkeypatch):
    """A game whose store data yields no genre must not stay a candidate."""
    monkeypatch.setattr(sync_service, "_enrich_candidates", lambda limit, skip: [(1, 100)])
    monkeypatch.setattr(sync_service, "_count_remaining", lambda skip: 0)
    # Zero genre links written -> the row remains "not enriched".
    monkeypatch.setattr(sync_service, "_apply_app_details", lambda game_id, details: 0)
    monkeypatch.setattr(steam_api, "fetch_app_details", lambda appid: _details(appid))

    result = sync_service.enrich_steam_metadata(limit=1, pause_seconds=0)
    assert result.enriched == 0
    assert result.skipped_appids == [100]  # prevents the client retry loop


def test_enrich_skips_game_after_write_error(monkeypatch):
    import psycopg2

    monkeypatch.setattr(sync_service, "_enrich_candidates", lambda limit, skip: [(1, 100)])
    monkeypatch.setattr(sync_service, "_count_remaining", lambda skip: 0)
    monkeypatch.setattr(steam_api, "fetch_app_details", lambda appid: _details(appid))

    def boom(game_id, details):
        raise psycopg2.Error("write failed")

    monkeypatch.setattr(sync_service, "_apply_app_details", boom)

    result = sync_service.enrich_steam_metadata(limit=1, pause_seconds=0)
    assert result.failed == 1
    assert result.skipped_appids == [100]  # prevents the client retry loop
    assert result.db_error is True
    assert result.remaining == -1


def test_enrich_counts_upstream_failures(monkeypatch):
    monkeypatch.setattr(sync_service, "_enrich_candidates", lambda limit, skip: [(1, 100)])
    monkeypatch.setattr(sync_service, "_count_remaining", lambda skip: 3)
    monkeypatch.setattr(sync_service, "_apply_app_details", lambda game_id, details: 1)

    def boom(appid):
        raise steam_api.SteamNetworkError("down")

    monkeypatch.setattr(steam_api, "fetch_app_details", boom)
    result = sync_service.enrich_steam_metadata(limit=1, pause_seconds=0)
    assert result.failed == 1
    assert result.enriched == 0


# --- SQL dialect guards ----------------------------------------------------


def test_enrich_sql_uses_opengauss_syntax():
    candidate_sql, candidate_params = sync_service._candidate_sql({1, 2})
    remaining_sql, remaining_params = sync_service._remaining_sql(set())
    for sql in (
        candidate_sql,
        remaining_sql,
        sync_service.UPSERT_GENRE_SQL,
        sync_service.UPDATE_GAME_METADATA_SQL,
        sync_service.LINK_GENRE_SQL,
    ):
        assert "ON CONFLICT" not in sql
    assert "ON DUPLICATE KEY UPDATE" in sync_service.UPSERT_GENRE_SQL
    # Skip list is expanded into placeholders, not passed as an array.
    assert "g.steam_appid NOT IN (%s, %s)" in candidate_sql
    assert candidate_params == [1, 2]
    assert "NOT IN" not in remaining_sql
    assert remaining_params == []


def test_enrich_does_not_overwrite_user_developer():
    sql = sync_service.UPDATE_GAME_METADATA_SQL
    assert "CASE WHEN developer IS NULL OR developer = ''" in sql


# --- route -----------------------------------------------------------------


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("FLASK_SECRET_KEY", "test-secret-key")
    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()


@pytest.fixture()
def signed_in_client(client):
    with client.session_transaction() as session:
        session["steam_user"] = {"steam_id64": "76561198000000000"}
    return client


@pytest.mark.parametrize("fallback", ["", "76561198000000000"])
def test_guest_can_browse_but_cannot_enrich(client, monkeypatch, fallback):
    from services import game_service

    monkeypatch.setattr(steam_api.Config, "STEAM_ID64", fallback)
    monkeypatch.setattr(game_service, "list_games", lambda **kwargs: ([], 0))

    def unexpected_enrichment(**kwargs):
        pytest.fail("Guest request reached the enrichment service")

    monkeypatch.setattr(sync_service, "enrich_steam_metadata", unexpected_enrichment)

    assert client.get("/library").status_code == 200
    assert client.get("/api/games").get_json()["items"] == []
    response = client.post("/api/steam/enrich", json={"limit": 10})
    assert response.status_code == 401
    assert response.get_json() == {"error": "Steam login is required to enrich metadata"}


def test_enrich_route_returns_batch_summary(signed_in_client, monkeypatch):
    monkeypatch.setattr(
        sync_service,
        "enrich_steam_metadata",
        lambda limit=10, skip_appids=None: sync_service.EnrichResult(
            processed=10, enriched=8, failed=1, remaining=4,
            rate_limited=True, skipped_appids=[999999],
        ),
    )
    response = signed_in_client.post("/api/steam/enrich", json={"limit": 10, "skip_appids": ["1"]})
    assert response.status_code == 200
    body = response.get_json()
    assert body["enriched"] == 8
    assert body["rate_limited"] is True
    assert body["skipped_appids"] == [999999]


def test_sync_route_requires_identity_when_nothing_configured(client, monkeypatch):
    monkeypatch.setattr(steam_api.Config, "STEAM_ID64", "", raising=False)
    response = client.post("/api/steam/sync")
    assert response.status_code == 400


# --- enrich route input validation ----------------------------------------


def test_enrich_route_rejects_non_object_body(signed_in_client):
    response = signed_in_client.post(
        "/api/steam/enrich", data="[1]", content_type="application/json"
    )
    assert response.status_code == 400


def test_enrich_route_ignores_invalid_skip_values(signed_in_client, monkeypatch):
    captured = {}

    def fake(limit=10, skip_appids=None):
        captured["skip"] = skip_appids
        return sync_service.EnrichResult()

    monkeypatch.setattr(sync_service, "enrich_steam_metadata", fake)
    body = {"skip_appids": [True, -5, 2**63, "12", "x", 999]}
    response = signed_in_client.post("/api/steam/enrich", json=body)
    assert response.status_code == 200
    # booleans, negatives, out-of-range and non-numeric values are dropped;
    # valid ints and numeric strings survive.
    assert captured["skip"] == {12, 999}


def test_enrich_uses_default_throttle_when_unset(monkeypatch):
    monkeypatch.setattr(sync_service, "_enrich_candidates", lambda limit, skip: [(1, 100)])
    monkeypatch.setattr(sync_service, "_count_remaining", lambda skip: 0)
    monkeypatch.setattr(sync_service, "_apply_app_details", lambda game_id, details: 1)
    monkeypatch.setattr(steam_api, "fetch_app_details", lambda appid: _details(appid))

    slept = []
    monkeypatch.setattr(sync_service.time, "sleep", lambda s: slept.append(s))

    sync_service.enrich_steam_metadata(limit=1)  # default pause
    assert slept == [sync_service.APP_DETAILS_PAUSE_SECONDS]


def test_enrich_stops_batch_after_write_error(monkeypatch):
    """A write failure must stop the batch: later candidates are not fetched."""
    import psycopg2

    monkeypatch.setattr(
        sync_service, "_enrich_candidates", lambda limit, skip: [(1, 100), (2, 200)]
    )

    fetched = []

    def real_fetch(appid):
        fetched.append(appid)
        return _details(appid)

    monkeypatch.setattr(steam_api, "fetch_app_details", real_fetch)

    def boom(game_id, details):
        raise psycopg2.Error("db gone")

    monkeypatch.setattr(sync_service, "_apply_app_details", boom)

    result = sync_service.enrich_steam_metadata(limit=2, pause_seconds=0)
    assert result.db_error is True
    assert result.remaining == -1
    assert result.failed == 1
    # The second candidate's appdetails was never requested.
    assert fetched == [100]


def test_enrich_flags_db_error_when_remaining_count_fails(monkeypatch):
    import psycopg2

    monkeypatch.setattr(sync_service, "_enrich_candidates", lambda limit, skip: [(1, 100)])
    monkeypatch.setattr(sync_service, "_apply_app_details", lambda game_id, details: 1)
    monkeypatch.setattr(steam_api, "fetch_app_details", lambda appid: _details(appid))

    def dead_count(skip):
        raise psycopg2.Error("db gone")

    monkeypatch.setattr(sync_service, "_count_remaining", dead_count)

    result = sync_service.enrich_steam_metadata(limit=1, pause_seconds=0)
    assert result.db_error is True
    assert result.remaining == -1
    assert result.enriched == 1  # the write itself succeeded


def test_enrich_route_reports_db_error_when_candidates_cannot_load(signed_in_client, monkeypatch):
    import psycopg2

    def dead_connection():
        raise psycopg2.OperationalError("tunnel dropped")

    def unexpected_store_request(appid):
        pytest.fail(f"Store request for {appid} before candidates were loaded")

    monkeypatch.setattr(sync_service, "get_connection", dead_connection)
    monkeypatch.setattr(steam_api, "fetch_app_details", unexpected_store_request)

    response = signed_in_client.post("/api/steam/enrich", json={"limit": 10})

    assert response.status_code == 200
    assert response.get_json() == {
        "db_error": True,
        "enriched": 0,
        "failed": 0,
        "processed": 0,
        "rate_limited": False,
        "remaining": -1,
        "skipped_appids": [],
    }

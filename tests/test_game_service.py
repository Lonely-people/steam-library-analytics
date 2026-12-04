"""Unit tests for game-service helpers that need no database."""

import pytest

from services import game_service


def test_clean_name_strips_and_rejects_blank():
    assert game_service._clean_name("  Hades  ") == "Hades"
    with pytest.raises(game_service.GameValidationError):
        game_service._clean_name("   ")
    with pytest.raises(game_service.GameValidationError):
        game_service._clean_name(None)
    with pytest.raises(game_service.GameValidationError):
        game_service._clean_name("x" * 256)


def test_clean_optional_str_returns_none_for_blank():
    assert game_service._clean_optional_str("", max_len=10, field="developer") is None
    assert game_service._clean_optional_str("  ", max_len=10, field="developer") is None
    assert game_service._clean_optional_str("Nintendo", max_len=10, field="developer") == "Nintendo"


def test_clean_optional_str_rejects_too_long():
    with pytest.raises(game_service.GameValidationError):
        game_service._clean_optional_str("x" * 11, max_len=10, field="developer")


def test_enum_constants_match_schema_checks():
    assert set(game_service.ACQUISITION_TYPES) == {
        "unknown", "paid", "free_to_play", "free_claimed", "gift",
    }
    assert not hasattr(game_service, "COMPLETION_STATUSES")


def test_list_select_joins_entries_and_counts_purchases():
    sql = game_service._LIST_SELECT
    assert "LEFT JOIN steam.library_entries" in sql
    assert "achievements_unlocked" in sql
    assert "achievements_total" in sql
    assert "completion_status" not in sql
    assert "progress_percent" not in sql
    assert "count(*)" in sql


def test_list_games_rejects_invalid_sort_and_genre():
    with pytest.raises(game_service.GameValidationError):
        game_service.list_games(sort="drop table")
    with pytest.raises(game_service.GameValidationError):
        game_service.list_games(genre_id=-1)


def test_list_games_applies_sort_and_genre_sql(monkeypatch):
    executed = []

    class FakeCursor:
        def execute(self, sql, params=None):
            executed.append((sql, params))

        def fetchone(self):
            return (0,)

        def fetchall(self):
            return []

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class FakeConn:
        def cursor(self):
            return FakeCursor()

        def close(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(game_service, "get_connection", lambda: FakeConn())
    games, total = game_service.list_games(genre_id=0, sort="playtime_desc")
    assert games == [] and total == 0
    assert any("NOT EXISTS" in sql for sql, _ in executed)
    assert any("ORDER BY COALESCE(e.play_minutes, 0) DESC" in sql for sql, _ in executed)

    executed.clear()
    game_service.list_games(genre_id=5, sort="purchases_desc")
    assert any("gg.genre_id = %s" in sql and params and 5 in params for sql, params in executed)
    assert any("ORDER BY purchase_count DESC" in sql for sql, _ in executed)


def test_list_games_route_rejects_non_int_genre():
    from app import create_app

    app = create_app()
    app.config["TESTING"] = True
    client = app.test_client()
    resp = client.get("/api/games?genre_id=abc")
    assert resp.status_code == 400
    assert "genre_id" in resp.get_json()["error"]

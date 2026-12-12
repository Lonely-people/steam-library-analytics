# 使用测试数据验证 game service 相关行为与边界条件。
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


def test_clean_game_ids_validation_and_dedup():
    assert game_service._clean_game_ids([3, 1, 3, 2]) == [3, 1, 2]
    for bad in ([], "123", None, [0], [-1], [True], ["1"], list(range(1, 202))):
        with pytest.raises(game_service.GameValidationError):
            game_service._clean_game_ids(bad)


def test_bulk_update_games_validation_and_sql(monkeypatch):
    with pytest.raises(game_service.GameValidationError):
        game_service.bulk_update_games([1])
    with pytest.raises(game_service.GameValidationError):
        game_service.bulk_update_games([1], acquisition_type="bogus")
    with pytest.raises(game_service.GameValidationError):
        game_service.bulk_update_games([1], purchase_records_complete="yes")

    executed = []

    class FakeCursor:
        def execute(self, sql, params=None):
            executed.append((sql, params))
            if "FROM steam.games" in sql:
                self._rows = [(1,), (2,)]
            elif "FROM steam.library_entries" in sql:
                self._rows = [(1,)]
            else:
                self._rows = []

        def fetchall(self):
            return self._rows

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
    updated = game_service.bulk_update_games(
        [1, 2, 1],
        acquisition_type="free_claimed",
        purchase_records_complete=True,
    )
    assert updated == 2
    assert any("INSERT INTO steam.library_entries" in sql and params == (2,) for sql, params in executed)
    assert any(
        "UPDATE steam.library_entries SET acquisition_type = %s, purchase_records_complete = %s" in sql
        and params == ("free_claimed", True, 1, 2)
        for sql, params in executed
    )


def test_bulk_update_route_handles_success_and_errors(monkeypatch):
    from app import create_app

    app = create_app()
    app.config["TESTING"] = True
    client = app.test_client()

    resp = client.post("/api/games/bulk", json=["bad"])
    assert resp.status_code == 400

    def fake_bulk(ids, *, acquisition_type=None, purchase_records_complete=None):
        if ids == [999]:
            raise game_service.GameNotFoundError("game not found")
        return len(ids)

    monkeypatch.setattr(game_service, "bulk_update_games", fake_bulk)
    ok = client.post(
        "/api/games/bulk",
        json={"game_ids": [1, 2], "acquisition_type": "gift", "purchase_records_complete": True},
    )
    assert ok.status_code == 200
    assert ok.get_json() == {"updated_count": 2}

    missing = client.post(
        "/api/games/bulk",
        json={"game_ids": [999], "acquisition_type": "gift"},
    )
    assert missing.status_code == 404


def test_list_games_applies_free_unknown_filter(monkeypatch):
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
    game_service.list_games(free_unknown_only=True)
    assert any(
        "is_free_to_play = TRUE" in sql and "NOT EXISTS" in sql and "steam.purchases" in sql
        for sql, _ in executed
    )


def test_apply_store_free_candidates_validation_and_updates(monkeypatch):
    with pytest.raises(game_service.GameValidationError):
        game_service.apply_store_free_candidates(mark_records_complete="yes")

    executed = []
    candidate_rows = [(11,), (12,)]

    class FakeCursor:
        def execute(self, sql, params=None):
            executed.append((sql, params))
            if "SELECT g.game_id" in sql:
                self._rows = list(candidate_rows)
            elif "FROM steam.library_entries" in sql:
                self._rows = [(11,), (12,)]
            else:
                self._rows = []

        def fetchall(self):
            return self._rows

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
    assert game_service.apply_store_free_candidates(mark_records_complete=True) == 2
    assert any(
        "UPDATE steam.library_entries SET acquisition_type = %s, purchase_records_complete = %s" in sql
        and params == ("free_to_play", True, 11, 12)
        for sql, params in executed
    )

    executed.clear()
    assert game_service.apply_store_free_candidates(mark_records_complete=False) == 2
    assert any(
        "UPDATE steam.library_entries SET acquisition_type = %s, updated_at = now()" in sql
        and params == ("free_to_play", 11, 12)
        for sql, params in executed
    )

    candidate_rows.clear()
    executed.clear()
    assert game_service.apply_store_free_candidates() == 0
    assert not any("UPDATE steam.library_entries" in sql for sql, _ in executed)


def test_store_free_routes(monkeypatch):
    from app import create_app

    app = create_app()
    app.config["TESTING"] = True
    client = app.test_client()

    monkeypatch.setattr(game_service, "count_store_free_candidates", lambda: 3)
    resp = client.get("/api/games/free-candidates")
    assert resp.status_code == 200
    assert resp.get_json() == {"count": 3}

    seen = {}

    def fake_apply(*, mark_records_complete=True):
        seen["flag"] = mark_records_complete
        return 3

    monkeypatch.setattr(game_service, "apply_store_free_candidates", fake_apply)
    apply_resp = client.post("/api/games/apply-store-free", json={})
    assert apply_resp.status_code == 200
    assert apply_resp.get_json() == {"updated_count": 3}
    assert seen["flag"] is True

    bad_resp = client.post("/api/games/apply-store-free", json=["nope"])
    assert bad_resp.status_code == 400

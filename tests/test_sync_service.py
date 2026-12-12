# 使用测试数据验证 sync service 相关行为与边界条件。
"""Unit tests for sync-service helpers that do not need a database.

Transaction and idempotency behaviour is exercised against the real
openGauss instance by tests/sync_check.py; these tests cover pure logic.
"""

from datetime import UTC, datetime, timedelta, timezone

from services import sync_service
from services.steam_api import OwnedGame


def test_icon_url_builds_steam_media_path():
    game = OwnedGame(appid=440, name="TF2", playtime_forever=0, img_icon_url="abc123")

    assert (
        sync_service._icon_url(game)
        == "https://media.steampowered.com/steamcommunity/public/images/apps/440/abc123.jpg"
    )


def test_icon_url_is_none_when_missing():
    game = OwnedGame(appid=1, name="x", playtime_forever=0, img_icon_url=None)

    assert sync_service._icon_url(game) is None


def test_upsert_sql_uses_openGauss_syntax():
    # openGauss rejects ON CONFLICT; guard against a future accidental revert.
    assert "ON CONFLICT" not in sync_service.UPSERT_GAME_SQL
    assert "ON DUPLICATE KEY UPDATE" in sync_service.UPSERT_GAME_SQL
    assert "ON DUPLICATE KEY UPDATE" in sync_service.UPSERT_ENTRY_SQL


def test_game_upsert_preserves_existing_image_when_new_one_missing():
    assert "COALESCE(EXCLUDED.image_url, steam.games.image_url)" in (
        sync_service.UPSERT_GAME_SQL
    )


def test_entry_upsert_only_touches_steam_owned_fields():
    # User-maintained and separately synced columns must never be overwritten
    # by owned-games library sync.
    for column in (
        "acquisition_type",
        "achievements_unlocked",
        "achievements_total",
        "achievements_synced_at",
        "purchase_records_complete",
        "is_hidden",
    ):
        assert column not in sync_service.UPSERT_ENTRY_SQL


def test_iso_serialises_timestamp_for_the_browser():
    # RFC 2822 (Flask's datetime default) cannot be parsed by new Date().
    assert (
        sync_service._iso(datetime(2026, 11, 30, 14, 36, 25))
        == "2026-11-30T14:36:25"
    )


def test_iso_keeps_none_for_running_syncs():
    assert sync_service._iso(None) is None


def test_iso_attaches_default_tz_only_when_naive():
    utc_naive = datetime(2026, 12, 4, 12, 23, 28)
    aware_plus8 = datetime(2026, 12, 4, 20, 23, 28, tzinfo=timezone(timedelta(hours=8)))

    assert sync_service._iso(utc_naive, UTC) == "2026-12-04T12:23:28+00:00"
    assert sync_service._iso(aware_plus8, UTC) == "2026-12-04T20:23:28+08:00"


def test_latest_sync_logs_tags_timestamps_with_db_timezone(monkeypatch):
    rows = [
        (2, datetime(2026, 12, 4, 12, 25, 0), None, "running", 0, None, 0),
        (1, datetime(2026, 12, 4, 20, 23, 25), datetime(2026, 12, 4, 20, 23, 28), "success", 12, None, 28800),
    ]

    class FakeCursor:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql, params=()):
            self.sql = sql
            self.params = params

        def fetchall(self):
            return rows

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def cursor(self):
            return FakeCursor()

        def close(self):
            pass

    monkeypatch.setattr(sync_service, "get_connection", lambda: FakeConn())

    items = sync_service.latest_sync_logs(limit=5)
    assert items == [
        {
            "sync_id": 2,
            "sync_started_at": "2026-12-04T12:25:00+00:00",
            "sync_finished_at": None,
            "status": "running",
            "fetched_count": 0,
            "message": None,
        },
        {
            "sync_id": 1,
            "sync_started_at": "2026-12-04T20:23:25+08:00",
            "sync_finished_at": "2026-12-04T20:23:28+08:00",
            "status": "success",
            "fetched_count": 12,
            "message": None,
        },
    ]


def test_sync_returns_failed_when_database_unreachable(monkeypatch):
    """A dead database must yield a failed result, not an exception, so the
    login callback can show a friendly notice instead of a 500 page."""
    import psycopg2

    def boom():
        raise psycopg2.OperationalError("connection refused")

    monkeypatch.setattr(sync_service, "_record_running_log", boom)

    result = sync_service.sync_steam_library(steam_id64="76561198000000000")
    assert result.status == "failed"
    assert result.error_code == "other"


def test_sync_returns_failed_when_connection_fails_midway(monkeypatch):
    """The second get_connection (after the Steam fetch) must also be safe."""
    import psycopg2

    def dead_connection():
        raise psycopg2.OperationalError("tunnel dropped")

    monkeypatch.setattr(sync_service, "_record_running_log", lambda: 1)
    monkeypatch.setattr(sync_service, "_safe_finish_log", lambda *a: None)
    monkeypatch.setattr(
        sync_service.steam_api,
        "fetch_owned_games",
        lambda steam_id64=None: type(
            "F", (), {"games": [], "steam_reported_count": 0}
        )(),
    )
    monkeypatch.setattr(sync_service, "get_connection", dead_connection)

    result = sync_service.sync_steam_library(steam_id64="76561198000000000")
    assert result.status == "failed"
    assert result.error_code == "other"


def test_sync_returns_failed_when_database_is_not_configured(monkeypatch):
    """A missing DB_NAME/DB_USER is a configuration problem, not a crash.

    The Steam login callback calls sync right after a successful OpenID
    check; it must still show a friendly notice instead of a 500 page.
    """
    from database.db import DatabaseConfigError

    def unconfigured():
        raise DatabaseConfigError("DB_NAME is not set")

    monkeypatch.setattr(sync_service, "_record_running_log", unconfigured)

    result = sync_service.sync_steam_library(steam_id64="76561198000000000")
    assert result.status == "failed"
    assert result.error_code == "other"

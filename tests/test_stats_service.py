# 使用测试数据验证 stats service 相关行为与边界条件。
"""Unit tests for statistics helpers that need no database."""

from decimal import Decimal

import pytest

from services import stats_service


class _RecordingCursor:
    """Stand-in for a psycopg2 cursor that records executed SQL."""

    def __init__(self, sql_log: list[str]) -> None:
        self._sql_log = sql_log

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self._sql_log.append(sql)

    def fetchall(self):
        return []

    def fetchone(self):
        return (0,)


class _RecordingConnection:
    def __init__(self, sql_log: list[str]) -> None:
        self._sql_log = sql_log

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def cursor(self):
        return _RecordingCursor(self._sql_log)

    def close(self):
        pass


@pytest.fixture()
def capture_sql(monkeypatch):
    """Patch the connection factory and return the list of executed SQL."""
    log: list[str] = []

    def fake_get_connection():
        return _RecordingConnection(log)

    monkeypatch.setattr(stats_service, "get_connection", fake_get_connection)
    return log


def test_yearly_spend_scopes_to_non_hidden_entries(capture_sql):
    assert stats_service.yearly_spend() == []
    sql = capture_sql[-1]
    assert "JOIN steam.library_entries" in sql
    assert "COALESCE(e.is_hidden, FALSE) = FALSE" in sql


def test_undated_purchase_count_scopes_to_non_hidden_entries(capture_sql):
    assert stats_service.undated_purchase_count() == 0
    sql = capture_sql[-1]
    assert "JOIN steam.library_entries" in sql
    assert "COALESCE(e.is_hidden, FALSE) = FALSE" in sql


def test_money_normalises_to_two_decimals():
    assert stats_service._money(None) == "0.00"
    assert stats_service._money(0) == "0.00"
    assert stats_service._money(Decimal(12)) == "12.00"
    assert stats_service._money(Decimal("12.345")) == "12.35"


def test_rate_returns_none_for_zero_denominator():
    assert stats_service._rate(0, 0) is None
    assert stats_service._rate(1, 0) is None


def test_rate_computes_percentage():
    assert stats_service._rate(1, 4) == 25.0
    assert stats_service._rate(1, 3) == 33.33


def test_overview_removes_completion_metrics(monkeypatch):
    sql_log: list[str] = []

    class _RowCursor:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, sql, params=None):
            sql_log.append(sql)

        def fetchone(self):
            if len(sql_log) == 1:
                return (5, 120, 1, Decimal("49.00"), 2)
            return (1,)

    class _Conn:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def cursor(self):
            return _RowCursor()

        def close(self):
            pass

    monkeypatch.setattr(stats_service, "get_connection", _Conn)
    ov = stats_service.overview()
    assert ov.total_games == 5
    assert ov.hidden_games == 1
    assert ov.unstarted_count == 1
    assert ov.unstarted_rate == 20.0
    assert not hasattr(ov, "uncompleted_rate")
    assert not hasattr(ov, "status_unknown_count")
    assert "completion_status" not in sql_log[0]


def test_net_paid_sql_excludes_refunds():
    assert "status = 'paid'" in stats_service._NET_PAID_SQL


def test_visible_entries_scope_is_non_hidden():
    assert "is_hidden" in stats_service._VISIBLE_ENTRIES
    assert "FALSE" in stats_service._VISIBLE_ENTRIES

# 使用测试数据验证 purchase service 相关行为与边界条件。
"""Unit tests for purchase-service validation that need no database."""

import datetime as dt
from decimal import Decimal

import pytest

from services import purchase_service


def test_parse_date_accepts_iso_and_null():
    assert purchase_service._parse_date("2025-03-14").isoformat() == "2025-03-14"
    assert purchase_service._parse_date(None) is None
    assert purchase_service._parse_date("") is None


@pytest.mark.parametrize("bad", ["2025-13-40", "14/03/2025", "2025-03-14T10:00:00"])
def test_parse_date_rejects_invalid(bad):
    with pytest.raises(purchase_service.PurchaseValidationError):
        purchase_service._parse_date(bad)


def test_parse_amount_rules():
    assert purchase_service._parse_amount("19.99") == Decimal("19.99")
    assert purchase_service._parse_amount(0) == Decimal("0.00")
    for bad in ("-1", "1.234", "", None, True, "abc"):
        with pytest.raises(purchase_service.PurchaseValidationError):
            purchase_service._parse_amount(bad)


def test_clean_type_and_status():
    assert purchase_service._clean_type(None) == "base"
    assert purchase_service._clean_type("dlc") == "dlc"
    assert purchase_service._clean_type("bundle") == "bundle"
    assert purchase_service._clean_status(None) == "paid"
    assert purchase_service._clean_status("refunded") == "refunded"
    with pytest.raises(purchase_service.PurchaseValidationError):
        purchase_service._clean_type("expansion")
    with pytest.raises(purchase_service.PurchaseValidationError):
        purchase_service._clean_status("pending")


def test_cost_state_unknown_when_records_incomplete():
    summary = purchase_service.CostSummary(
        library_id=1, game_name="X", records_complete=False, record_count=0,
        net_paid=Decimal("0.00"), refunded_total=Decimal("0.00"),
        play_minutes=0, acquisition_type="paid",
    )
    assert summary.cost_state == "unknown", "missing records must not mean free"
    assert summary.cost_per_hour is None


def test_cost_state_free_for_zero_cost_complete_record():
    summary = purchase_service.CostSummary(
        library_id=1, game_name="X", records_complete=True, record_count=0,
        net_paid=Decimal("0.00"), refunded_total=Decimal("0.00"),
        play_minutes=10, acquisition_type="free_to_play",
    )
    assert summary.cost_state == "free"


def test_cost_per_hour_avoids_division_by_zero():
    summary = purchase_service.CostSummary(
        library_id=1, game_name="X", records_complete=True, record_count=1,
        net_paid=Decimal("60.00"), refunded_total=Decimal("0.00"),
        play_minutes=0, acquisition_type="paid",
    )
    assert summary.cost_per_hour is None


def test_cost_per_hour_calculation_and_scale():
    summary = purchase_service.CostSummary(
        library_id=1, game_name="X", records_complete=True, record_count=1,
        net_paid=Decimal("98.00"), refunded_total=Decimal("0.00"),
        play_minutes=120, acquisition_type="paid",
    )
    assert summary.cost_per_hour == Decimal("49.00")


def test_amounts_are_normalised_to_two_decimals():
    # Decimal("0") has scale 0, which is exactly what SUM() over no rows
    # returns; the dataclass must normalise it.
    summary = purchase_service.CostSummary(
        library_id=1, game_name="X", records_complete=True, record_count=0,
        net_paid=Decimal("0"), refunded_total=Decimal("0"),  # noqa: FURB157
        play_minutes=0, acquisition_type="free_to_play",
    )
    assert str(summary.net_paid) == "0.00"
    assert str(summary.refunded_total) == "0.00"


def test_refunded_purchase_has_zero_effective_amount():
    purchase = purchase_service.Purchase(
        purchase_id=1, library_id=1, game_id=1, game_name="X", purchase_date=None,
        paid_amount=Decimal("68.00"), purchase_type="base", status="refunded", notes=None,
    )
    assert purchase.effective_amount == Decimal("0.00")


# --- create_purchase: completeness flag shares the insert transaction -----


class _Cursor:
    def __init__(self, library_id: int) -> None:
        self.executed: list[tuple[str, tuple]] = []
        self._library_id = library_id

    def execute(self, sql, params=()):
        self.executed.append((sql, params))
        if sql.startswith("SELECT library_id FROM steam.library_entries"):
            self._result = (self._library_id,)
        elif sql.startswith("SELECT 1 FROM steam.games"):
            self._result = (1,)
        elif "INSERT INTO steam.purchases" in sql:
            self._result = (7,)
        elif "SELECT p.purchase_id" in sql:
            self._result = (
                7, self._library_id, 1, "Hades", dt.date(2025, 3, 14),
                Decimal("46.00"), "base", "paid", None,
            )
        else:
            self._result = None

    def fetchone(self):
        return self._result

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Connection:
    def __init__(self, cursor) -> None:
        self._cursor = cursor

    def cursor(self):
        return self._cursor

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def close(self):
        pass


def _patch_create(monkeypatch, library_id=10):
    cursor = _Cursor(library_id)
    monkeypatch.setattr(purchase_service, "get_connection", lambda: _Connection(cursor))
    return cursor


def test_create_purchase_marks_complete_in_same_transaction(monkeypatch):
    cursor = _patch_create(monkeypatch)
    purchase_service.create_purchase({
        "game_id": 1, "paid_amount": "46.00", "mark_records_complete": True,
    })
    flags = [params for sql, params in cursor.executed
             if "purchase_records_complete = TRUE" in sql]
    assert flags == [(10,)]


def test_create_purchase_without_flag_leaves_completeness_untouched(monkeypatch):
    cursor = _patch_create(monkeypatch)
    purchase_service.create_purchase({"game_id": 1, "paid_amount": "46.00"})
    assert not [sql for sql, _ in cursor.executed if "purchase_records_complete" in sql]


def test_create_purchase_rejects_non_boolean_complete_flag(monkeypatch):
    _patch_create(monkeypatch)
    with pytest.raises(purchase_service.PurchaseValidationError):
        purchase_service.create_purchase({
            "game_id": 1, "paid_amount": "46.00", "mark_records_complete": "yes",
        })


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"status": "paid", "paid_amount": Decimal("46.00"), "purchase_type": "base"}, "paid"),
        ({"status": "paid", "paid_amount": Decimal("98.00"), "purchase_type": "bundle"}, "paid"),
        ({"status": "paid", "paid_amount": Decimal("18.00"), "purchase_type": "dlc"}, None),
        ({"status": "refunded", "paid_amount": Decimal("46.00"), "purchase_type": "base"}, None),
        ({"status": "paid", "paid_amount": Decimal("0.00"), "purchase_type": "base"}, None),
        (
            {
                "status": "paid",
                "paid_amount": Decimal("0.00"),
                "purchase_type": "base",
                "notes": "Purchase · gift",
                "allow_gift_note": True,
            },
            "gift",
        ),
        (
            {
                "status": "paid",
                "paid_amount": Decimal("0.00"),
                "purchase_type": "base",
                "notes": "好友赠礼",
                "allow_gift_note": False,
            },
            None,
        ),
        (
            {
                "status": "paid",
                "paid_amount": Decimal("0.00"),
                "purchase_type": "dlc",
                "notes": "gift",
                "allow_gift_note": True,
            },
            None,
        ),
    ],
)
def test_infer_acquisition_from_purchase(kwargs, expected):
    assert purchase_service.infer_acquisition_from_purchase(**kwargs) == expected


def test_create_purchase_promotes_unknown_only_for_paid_base_or_bundle(monkeypatch):
    cursor = _patch_create(monkeypatch, library_id=10)
    purchase_service.create_purchase({
        "game_id": 1, "paid_amount": "46.00", "purchase_type": "base", "status": "paid",
    })
    promotions = [
        (sql, params) for sql, params in cursor.executed
        if "SET acquisition_type = %s" in sql
    ]
    assert len(promotions) == 1
    assert "acquisition_type = 'unknown'" in promotions[0][0]
    assert promotions[0][1] == ("paid", 10)

    cursor.executed.clear()
    purchase_service.create_purchase({
        "game_id": 1, "paid_amount": "18.00", "purchase_type": "dlc", "status": "paid",
    })
    assert not [sql for sql, _ in cursor.executed if "SET acquisition_type" in sql]

    cursor.executed.clear()
    purchase_service.create_purchase({
        "game_id": 1, "paid_amount": "46.00", "purchase_type": "base", "status": "refunded",
    })
    assert not [sql for sql, _ in cursor.executed if "SET acquisition_type" in sql]

# 验证 purchase import 相关行为；实际数据库检查需使用调用者配置的环境。
"""S9-1 verification: preview matching and commit against the real database.

Samples come from tests/fixtures/purchase_import and are SIMULATED. The
script creates temporary games prefixed with ``__S9_IMPORT_CHECK__``, runs a
preview and a commit through the service layer, then deletes everything it
created. It never touches rows outside that prefix.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from database.db import transaction
from services import purchase_import_service as svc
from services import purchase_service

PREFIX = "__S9_IMPORT_CHECK__"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "purchase_import"


def cleanup() -> None:
    with transaction() as cur:
        cur.execute("DELETE FROM steam.games WHERE game_name LIKE %s", (f"{PREFIX}%",))


def create_game(name: str, *, appid: int | None = None) -> int:
    with transaction() as cur:
        cur.execute(
            "INSERT INTO steam.games (game_name, steam_appid, source) "
            "VALUES (%s, %s, 'manual') RETURNING game_id",
            (f"{PREFIX} {name}", appid),
        )
        game_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO steam.library_entries (game_id) VALUES (%s)", (game_id,)
        )
    return game_id


def main() -> int:
    cleanup()
    hades_id = create_game("Hades", appid=1145360)
    witcher_id = create_game("The Witcher 3: Wild Hunt", appid=292030)

    print("=== preview (database-backed, simulated HTML) ===")
    raw = (FIXTURES / "steam_history_en.html").read_text(encoding="utf-8")
    # Prefix the seeded titles so the check is isolated from any real rows.
    content = raw.replace(">Hades<", f">{PREFIX} Hades<").replace(
        ">The Witcher 3: Wild Hunt<", f">{PREFIX} The Witcher 3: Wild Hunt<"
    )
    preview = svc.build_preview(content)
    print("detected_format:", preview["detected_format"])
    print("summary:", preview["summary"])
    print("skipped_reasons:", preview["skipped_reasons"])

    matched = {
        item["raw_title"]: item for item in preview["items"]
        if item["matched_game_id"] in (hades_id, witcher_id)
    }
    assert matched, "expected the seeded games to be matched by name/appid"
    assert all(item["match_status"] == "matched" for item in matched.values())

    selected = [item for item in preview["items"] if item["selected"]]
    assert all(item["matched_game_id"] is not None for item in selected)
    assert all(item["paid_amount"] is not None for item in selected)
    assert all(not item["is_duplicate"] for item in selected)
    for item in preview["items"]:
        if item["requires_cny_conversion"] or item["match_status"] != "matched":
            assert item["selected"] is False, item
    print(f"selected rows: {len(selected)}; none foreign/unmatched/duplicate")
    assert any(game["game_id"] == hades_id for game in preview["games"])

    print("\n=== bundled and split orders (SIMULATED) ===")
    bundle_html = (
        (FIXTURES / "steam_history_bundles.html").read_text(encoding="utf-8")
        .replace(">Hades<", f">{PREFIX} Hades<")
        .replace(
            ">The Witcher 3: Wild Hunt<",
            f">{PREFIX} The Witcher 3: Wild Hunt<",
        )
    )
    bundle_preview = svc.build_preview(bundle_html)
    bundle_rows = [
        item for item in bundle_preview["items"] if item["purchase_type"] == "bundle"
    ]
    assert {item["raw_title"] for item in bundle_rows if item["matched_game_id"]} == {
        f"{PREFIX} The Witcher 3: Wild Hunt", f"{PREFIX} Hades",
    }, bundle_rows
    elden = next(
        item for item in bundle_rows if item["raw_title"] == "ELDEN RING"
    )
    assert elden["matched_game_id"] is None
    assert "ELDEN RING - Season Pass" in elden["notes"]
    assert "ELDEN RING - Soundtrack" in elden["notes"]
    witcher_bundle = next(
        item for item in bundle_rows
        if item["raw_title"] == f"{PREFIX} The Witcher 3: Wild Hunt"
    )
    assert witcher_bundle["matched_game_id"] == witcher_id
    assert witcher_bundle["paid_amount"] == "128.00"
    assert witcher_bundle["selected"] is True
    print("bundle rows ->", [(i["raw_title"], i["paid_amount"]) for i in bundle_rows])

    split_rows = [
        item for item in bundle_preview["items"]
        if item["order_title"] == "Hollow Knight / Hollow Knight: Silksong"
    ]
    assert len(split_rows) == 2
    assert [row["paid_amount"] for row in split_rows] == ["45.00", "45.00"]
    assert sum(purchase_service.Decimal(row["paid_amount"]) for row in split_rows) == purchase_service.Decimal("90.00")
    # Library only knows "Hollow Knight"; the second product stays unbound but
    # keeps its allocated share for the user to review.
    assert split_rows[0]["selected"] is True
    assert all(row["match_status"] == "matched" or not row["selected"] for row in split_rows)
    print("split rows ->", [(i["raw_title"], i["paid_amount"]) for i in split_rows])

    print("\n=== commit (single transaction) ===")
    items = [
        {
            "game_id": hades_id,
            "purchase_date": "2025-06-08",
            "paid_amount": "46.00",
            "purchase_type": "base",
            "status": "paid",
            "notes": "SIMULATED import check",
            "mark_records_complete": True,
        },
        {
            "game_id": witcher_id,
            "purchase_date": "2025-03-14",
            "paid_amount": "68.00",
            "purchase_type": "base",
            "status": "paid",
        },
    ]
    result = svc.commit_import(items)
    print("commit ->", result)
    assert result == {
        "imported_count": 2,
        "updated_complete_games": 1,
        "updated_acquisition_count": 2,
        "updated_paid_count": 2,
        "updated_gift_count": 0,
    }

    with transaction() as cur:
        cur.execute(
            "SELECT e.game_id, p.paid_amount, p.status, e.purchase_records_complete, "
            "e.acquisition_type "
            "FROM steam.purchases p "
            "JOIN steam.library_entries e ON e.library_id = p.library_id "
            "WHERE e.game_id IN (%s, %s) ORDER BY p.purchase_id",
            (hades_id, witcher_id),
        )
        rows = cur.fetchall()
    print("purchases in DB:", rows)
    assert len(rows) == 2
    assert rows[0][3] is True and rows[1][3] is False
    assert rows[0][4] == "paid" and rows[1][4] == "paid"

    print("\n=== refund rows keep the absolute amount and 'refunded' status ===")
    svc.commit_import([{
        "game_id": hades_id,
        "purchase_date": "2025-06-10",
        "paid_amount": "46.00",
        "status": "refunded",
    }])
    with transaction() as cur:
        cur.execute(
            "SELECT p.paid_amount, p.status FROM steam.purchases p "
            "JOIN steam.library_entries e ON e.library_id = p.library_id "
            "WHERE e.game_id = %s AND p.purchase_date = DATE '2025-06-10'",
            (hades_id,),
        )
        refund_amount, refund_status = cur.fetchone()
    print("refund row:", refund_amount, refund_status)
    assert refund_amount == purchase_service.Decimal("46.00")
    assert refund_status == "refunded"

    print("\n=== re-preview detects the committed rows as duplicates ===")
    again = svc.build_preview(content)
    duplicate_dates = {
        (item["matched_game_id"], item["purchase_date"])
        for item in again["items"]
        if item["is_duplicate"] and item["duplicate_source"] == "database"
    }
    print("database duplicates:", sorted(map(str, duplicate_dates)))
    assert (hades_id, "2025-06-08") in duplicate_dates
    assert (witcher_id, "2025-03-14") in duplicate_dates
    assert all(
        not item["selected"]
        for item in again["items"]
        if item["is_duplicate"]
    )

    print("\n=== rollback: one bad row must abort the whole batch ===")
    with transaction() as cur:
        cur.execute(
            "SELECT count(*) FROM steam.purchases p "
            "JOIN steam.library_entries e ON e.library_id = p.library_id "
            "WHERE e.game_id IN (%s, %s)",
            (hades_id, witcher_id),
        )
        before = cur.fetchone()[0]
    try:
        svc.commit_import([
            {"game_id": hades_id, "paid_amount": "10.00"},
            {"game_id": 999999999, "paid_amount": "10.00"},
        ])
    except svc.PurchaseImportValidationError as exc:
        print("rejected ->", exc.message)
    else:
        raise AssertionError("commit with a missing game must fail")
    with transaction() as cur:
        cur.execute(
            "SELECT count(*) FROM steam.purchases p "
            "JOIN steam.library_entries e ON e.library_id = p.library_id "
            "WHERE e.game_id IN (%s, %s)",
            (hades_id, witcher_id),
        )
        after = cur.fetchone()[0]
    print(f"rows before={before} after={after}")
    assert before == after, "partial import must not persist"

    print("\n=== cost service sees imported records ===")
    summary = purchase_service.cost_summary(hades_id)
    print("cost ->", summary.net_paid, summary.cost_state, summary.records_complete)
    assert summary.net_paid == purchase_service.Decimal("46.00")
    assert summary.cost_state == "paid"
    assert summary.records_complete is True

    print("\n=== cleanup ===")
    cleanup()
    print("done")
    print("\nall S9-1 checks passed (real database, SIMULATED samples)")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as exc:
        print(f"CHECK FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1)

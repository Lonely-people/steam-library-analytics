# 验证 complete defaults 相关行为；实际数据库检查需使用调用者配置的环境。
"""Verify the new completion defaults against the real database.

Covers the three user-facing paths this change touches:

* ``POST /api/purchases`` writes the record and flips the game's
  ``purchase_records_complete`` flag in the same transaction, and leaves
  it untouched when the flag is absent.
* Import preview pre-checks ``mark_records_complete`` for rows that do
  not say otherwise, and honours an explicit ``false``.
* The library editor path (``PUT /api/games``) still works for manual
  edits in both directions.

All rows are prefixed and removed in ``cleanup``; no existing data touched.
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app
from database.db import get_connection, transaction

PREFIX = "__COMPLETE_DEFAULT_CHECK__"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "purchase_import"


def cleanup() -> None:
    with transaction() as cur:
        cur.execute(
            "DELETE FROM steam.games WHERE game_name LIKE %s", (f"{PREFIX}%",)
        )


def complete_flag(game_id: int) -> bool:
    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "SELECT purchase_records_complete FROM steam.library_entries "
                "WHERE game_id = %s",
                (game_id,),
            )
            return cur.fetchone()[0]
    finally:
        conn.close()


def main() -> int:
    cleanup()
    app = create_app()
    app.config["TESTING"] = True
    client = app.test_client()

    def create_game(name: str) -> int:
        r = client.post("/api/games", json={"game_name": f"{PREFIX} {name}"})
        assert r.status_code == 201, r.get_json()
        return r.get_json()["game_id"]

    try:
        print("=== POST /api/purchases with the flag in the same transaction ===")
        marked = create_game("Marked")
        r = client.post("/api/purchases", json={
            "game_id": marked, "purchase_date": "2025-06-08",
            "paid_amount": "46.00", "mark_records_complete": True,
        })
        print("create (flag) ->", r.status_code)
        assert r.status_code == 201, r.get_json()
        print("  purchase_records_complete ->", complete_flag(marked))
        assert complete_flag(marked) is True

        print("\n=== POST /api/purchases without the flag leaves it alone ===")
        untouched = create_game("Untouched")
        r = client.post("/api/purchases", json={
            "game_id": untouched, "paid_amount": "10.00",
        })
        assert r.status_code == 201, r.get_json()
        print("  purchase_records_complete ->", complete_flag(untouched))
        assert complete_flag(untouched) is False

        print("\n=== non-boolean flag is rejected before any write ===")
        before = len(client.get("/api/purchases", query_string={
            "game_id": marked,
        }).get_json()["items"])
        r = client.post("/api/purchases", json={
            "game_id": marked, "paid_amount": "5.00", "mark_records_complete": "yes",
        })
        print("bad flag ->", r.status_code, r.get_json())
        assert r.status_code == 400
        after = len(client.get("/api/purchases", query_string={
            "game_id": marked,
        }).get_json()["items"])
        assert after == before, "rejected request must not add a record"

        print("\n=== manual edit still flips the flag both ways ===")
        r = client.put(f"/api/games/{marked}", json={"purchase_records_complete": False})
        assert r.status_code == 200, r.get_json()
        print("  set false ->", complete_flag(marked))
        assert complete_flag(marked) is False
        r = client.put(f"/api/games/{marked}", json={"purchase_records_complete": True})
        assert r.status_code == 200, r.get_json()
        print("  set true  ->", complete_flag(marked))
        assert complete_flag(marked) is True

        print("\n=== import preview defaults to complete, honours explicit false ===")
        content = (
            "game_name,paid_amount,mark_records_complete\n"
            f"{PREFIX} Marked,20.00,\n"
            f"{PREFIX} Marked,21.00,false\n"
            f"{PREFIX} Marked,22.00,true\n"
        )
        r = client.post("/api/purchases/import/preview", json={
            "content": content, "source_hint": "csv",
        })
        assert r.status_code == 200, r.get_json()
        flags = [item["mark_records_complete"] for item in r.get_json()["items"]]
        print("  preview flags ->", flags)
        assert flags == [True, False, True]

        print("\n=== import commit marks the involved game ===")
        target = create_game("Imported")
        r = client.post("/api/purchases/import/commit", json={"items": [{
            "game_id": target, "purchase_date": "2025-07-01",
            "paid_amount": "30.00", "mark_records_complete": True,
        }]})
        assert r.status_code == 201, r.get_json()
        print("  commit ->", r.get_json(), "flag ->", complete_flag(target))
        assert r.get_json()["updated_complete_games"] == 1
        assert complete_flag(target) is True

        print("\n=== real Steam-history upload keeps the default ===")
        upload = {
            "source_hint": "steam_html",
            "file": (
                io.BytesIO((FIXTURES / "steam_history_en.html").read_bytes()),
                "history.html",
            ),
        }
        r = client.post(
            "/api/purchases/import/preview", data=upload,
            content_type="multipart/form-data",
        )
        assert r.status_code == 200, r.get_json()
        html_flags = [item["mark_records_complete"] for item in r.get_json()["items"]]
        print("  html row flags ->", set(html_flags))
        assert set(html_flags) == {True}, "Steam history rows have no such column"

        print("\nall completion-default checks passed (real database)")
        return 0
    finally:
        print("\n=== cleanup ===")
        cleanup()


if __name__ == "__main__":
    sys.exit(main())

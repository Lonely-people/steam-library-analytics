# 验证 hidden purchase options 相关行为；实际数据库检查需使用调用者配置的环境。
"""Fix check: a hidden game's purchase record stays usable on /purchases.

Reproduces the reported bug against the real database and the real API:
create a manual game, give it a purchase record, hide it, then verify
that the game list the purchases page requests (include_hidden=true)
still contains it and /api/purchases still lists the record.

All data uses the __HIDDEN_OPTIONS_CHECK__ prefix and is removed at the
end, so nothing real is touched.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app
from database.db import transaction

PREFIX = "__HIDDEN_OPTIONS_CHECK__"


def cleanup() -> None:
    with transaction() as cur:
        cur.execute("DELETE FROM steam.games WHERE game_name LIKE %s", (f"{PREFIX}%",))


def main() -> int:
    cleanup()
    app = create_app()
    app.config["TESTING"] = True
    client = app.test_client()

    try:
        print("=== create a manual game and a purchase record ===")
        r = client.post("/api/games", json={"game_name": f"{PREFIX} Hidden Purchase"})
        assert r.status_code == 201, r.get_json()
        game_id = r.get_json()["game_id"]
        r = client.post("/api/purchases", json={
            "game_id": game_id, "purchase_date": "2025-05-05",
            "paid_amount": "66.00", "purchase_type": "base", "status": "paid",
        })
        print("POST /api/purchases ->", r.status_code)
        assert r.status_code == 201, r.get_json()
        purchase_id = r.get_json()["purchase_id"]

        print("\n=== hide the game ===")
        r = client.put(f"/api/games/{game_id}", json={"is_hidden": True})
        print("PUT is_hidden=True ->", r.status_code, "is_hidden =", r.get_json()["is_hidden"])
        assert r.status_code == 200 and r.get_json()["is_hidden"] is True

        print("\n=== /api/purchases still returns its record (the bug's premise) ===")
        items = client.get("/api/purchases", query_string={"game_id": game_id}).get_json()["items"]
        print("records for hidden game ->", len(items))
        assert len(items) == 1 and items[0]["purchase_id"] == purchase_id

        print("\n=== old request (no include_hidden) omits the hidden game ===")
        old = client.get("/api/games", query_string={"limit": 200}).get_json()
        old_ids = {g["game_id"] for g in old["items"]}
        print(f"game_id {game_id} in default /api/games ->", game_id in old_ids)
        assert game_id not in old_ids, "precondition: default list must exclude it"

        print("\n=== fixed request (include_hidden=true) contains it, flagged hidden ===")
        page_total, offset, found = 0, 0, None
        while True:
            body = client.get("/api/games", query_string={
                "limit": 200, "offset": offset, "include_hidden": "true",
            }).get_json()
            page_total = body["total"]
            for g in body["items"]:
                if g["game_id"] == game_id:
                    found = g
            if len(body["items"]) < 200 or offset + 200 >= page_total:
                break
            offset += 200
        print("total with include_hidden ->", page_total, "| visible total ->", old["total"])
        print("hidden game found ->", found is not None,
              "| is_hidden =", found and found["is_hidden"],
              "| name =", found and found["game_name"])
        assert found is not None
        assert found["is_hidden"] is True

        print("\n=== the record still shows the right game name for the edit modal ===")
        record = client.get("/api/purchases", query_string={"game_id": game_id}).get_json()["items"][0]
        print("record game_name ->", record["game_name"])
        assert record["game_name"] == f"{PREFIX} Hidden Purchase"

        print("\n=== PUT /api/purchases/<id> still saves against the hidden game ===")
        r = client.put(f"/api/purchases/{purchase_id}", json={
            "game_id": game_id, "purchase_date": "2025-05-06",
            "paid_amount": "77.00", "purchase_type": "dlc", "status": "paid",
            "notes": "edited while hidden",
        })
        print("PUT ->", r.status_code, r.get_json())
        assert r.status_code == 200, r.get_json()
        updated = r.get_json()
        assert updated["purchase_id"] == purchase_id
        assert updated["game_id"] == game_id
        assert updated["game_name"] == f"{PREFIX} Hidden Purchase"
        assert updated["paid_amount"] == "77.00"
        assert updated["purchase_type"] == "dlc"
        assert updated["notes"] == "edited while hidden"

        print("\n=== GET /api/games/<id>/cost still aggregates the hidden game ===")
        r = client.get(f"/api/games/{game_id}/cost")
        print("cost ->", r.status_code, r.get_json())
        assert r.status_code == 200, r.get_json()
        cost = r.get_json()
        assert cost["game_id"] == game_id
        assert cost["game_name"] == f"{PREFIX} Hidden Purchase"
        assert cost["record_count"] == 1
        assert cost["net_paid"] == "77.00"
        assert cost["refunded_total"] == "0.00"
        assert cost["play_minutes"] == 0
        assert cost["cost_per_hour"] is None, "unplayed game must not divide by zero"

        print("\nALL CHECKS PASSED")
        return 0
    finally:
        cleanup()
        with transaction() as cur:
            cur.execute(
                "SELECT count(*) FROM steam.games WHERE game_name LIKE %s", (f"{PREFIX}%",)
            )
            print("cleanup remaining rows ->", cur.fetchone()[0])


if __name__ == "__main__":
    raise SystemExit(main())

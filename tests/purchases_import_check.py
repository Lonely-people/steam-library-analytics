# 验证 purchases import 相关行为；实际数据库检查需使用调用者配置的环境。
"""S9-2 verification: import HTTP endpoints against the real database.

Exercises template download, preview (JSON body and multipart upload) and
commit through Flask's test client, then confirms the rows and checks that
a failed commit leaves nothing behind. Samples are SIMULATED; created data
carries the ``__S9_IMPORT_API_CHECK__`` prefix and is deleted at the end.
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app
from database.db import transaction

PREFIX = "__S9_IMPORT_API_CHECK__"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "purchase_import"


def cleanup() -> None:
    with transaction() as cur:
        cur.execute("DELETE FROM steam.games WHERE game_name LIKE %s", (f"{PREFIX}%",))


def create_game(name: str) -> int:
    with transaction() as cur:
        cur.execute(
            "INSERT INTO steam.games (game_name, source) VALUES (%s, 'manual') "
            "RETURNING game_id",
            (f"{PREFIX} {name}",),
        )
        game_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO steam.library_entries (game_id) VALUES (%s)", (game_id,)
        )
    return game_id


def count_purchases(game_id: int) -> int:
    with transaction() as cur:
        cur.execute(
            "SELECT count(*) FROM steam.purchases p "
            "JOIN steam.library_entries e ON e.library_id = p.library_id "
            "WHERE e.game_id = %s",
            (game_id,),
        )
        return cur.fetchone()[0]


def main() -> int:
    cleanup()
    hades_id = create_game("Hades")
    app = create_app()
    app.config["TESTING"] = True
    client = app.test_client()

    print("=== template downloads ===")
    csv_response = client.get("/api/purchases/import/template")
    print("csv ->", csv_response.status_code, csv_response.headers["Content-Type"])
    assert csv_response.status_code == 200
    assert "attachment" in csv_response.headers["Content-Disposition"]
    assert csv_response.data.startswith(b"\xef\xbb\xbf")

    json_response = client.get("/api/purchases/import/template?format=json")
    print("json ->", json_response.status_code, json_response.headers["Content-Type"])
    assert json_response.status_code == 200

    bad_format = client.get("/api/purchases/import/template?format=xml")
    print("bad format ->", bad_format.status_code)
    assert bad_format.status_code == 400

    print("\n=== preview: JSON body with a duplicate of the same batch ===")
    body = {
        "source_hint": "csv",
        "content": (
            "game_name,paid_amount,purchase_date\n"
            f"{PREFIX} Hades,46.00,2025-06-08\n"
            f"{PREFIX} Hades,46.00,2025-06-08\n"
            "nope,10.00,2025-01-01\n"
            "missing,1.234,2025-01-01\n"
        ),
    }
    response = client.post("/api/purchases/import/preview", json=body)
    print("preview ->", response.status_code)
    assert response.status_code == 400, "invalid CSV row must be rejected, not partly parsed"

    body["content"] = (
        "game_name,paid_amount,purchase_date\n"
        f"{PREFIX} Hades,46.00,2025-06-08\n"
        f"{PREFIX} Hades,46.00,2025-06-08\n"
        "Unknown Title,10.00,2025-01-01\n"
    )
    response = client.post("/api/purchases/import/preview", json=body)
    assert response.status_code == 200, response.get_json()
    payload = response.get_json()
    print("summary ->", payload["summary"])
    assert payload["summary"]["duplicate_count"] == 1
    assert payload["summary"]["unmatched_count"] == 1
    duplicates = [item for item in payload["items"] if item["is_duplicate"]]
    assert duplicates[0]["selected"] is False
    unmatched = [item for item in payload["items"] if item["match_status"] == "unmatched"]
    assert unmatched[0]["selected"] is False

    print("\n=== preview: multipart HTML upload ===")
    upload = {
        "source_hint": "steam_html",
        "file": (
            io.BytesIO((FIXTURES / "steam_history_en.html").read_bytes()),
            "history.html",
        ),
    }
    response = client.post(
        "/api/purchases/import/preview", data=upload, content_type="multipart/form-data"
    )
    print("upload ->", response.status_code, response.get_json()["summary"])
    assert response.status_code == 200
    assert response.get_json()["detected_format"] == "steam_html"

    print("\n=== preview: non-UTF-8 upload is a readable 400 ===")
    response = client.post(
        "/api/purchases/import/preview",
        data={"file": (io.BytesIO(b"\xff\xfe\x00H"), "history.html")},
        content_type="multipart/form-data",
    )
    print("non-utf8 ->", response.status_code, response.get_json()["error"])
    assert response.status_code == 400

    print("\n=== commit: rows land in one transaction ===")
    commit = client.post(
        "/api/purchases/import/commit",
        json={
            "items": [
                {
                    "game_id": hades_id,
                    "purchase_date": "2025-06-08",
                    "paid_amount": "46.00",
                    "purchase_type": "base",
                    "status": "paid",
                    "notes": "SIMULATED API check",
                    "mark_records_complete": True,
                },
                {
                    "game_id": hades_id,
                    "purchase_date": "2025-06-10",
                    "paid_amount": "46.00",
                    "status": "refunded",
                },
            ]
        },
    )
    print("commit ->", commit.status_code, commit.get_json())
    assert commit.status_code == 201
    assert commit.get_json() == {
        "imported_count": 2,
        "updated_complete_games": 1,
        "updated_acquisition_count": 1,
        "updated_paid_count": 1,
        "updated_gift_count": 0,
    }
    assert count_purchases(hades_id) == 2

    with transaction() as cur:
        cur.execute(
            "SELECT purchase_records_complete, acquisition_type FROM steam.library_entries "
            "WHERE game_id = %s",
            (hades_id,),
        )
        complete_flag, acq_type = cur.fetchone()
        assert complete_flag is True
        assert acq_type == "paid"

    print("\n=== second preview flags the committed rows as database duplicates ===")
    response = client.post(
        "/api/purchases/import/preview",
        json={
            "source_hint": "csv",
            "content": f"game_name,paid_amount,purchase_date\n{PREFIX} Hades,46.00,2025-06-08\n",
        },
    )
    item = response.get_json()["items"][0]
    print("duplicate ->", item["is_duplicate"], item["duplicate_source"], item["selected"])
    assert item["is_duplicate"] is True
    assert item["duplicate_source"] == "database"
    assert item["selected"] is False

    print("\n=== commit: a bad row rolls back the whole batch ===")
    before = count_purchases(hades_id)
    response = client.post(
        "/api/purchases/import/commit",
        json={
            "items": [
                {"game_id": hades_id, "paid_amount": "1.00"},
                {"game_id": 999999999, "paid_amount": "1.00"},
            ]
        },
    )
    print("commit with missing game ->", response.status_code, response.get_json()["error"])
    assert response.status_code == 400
    after = count_purchases(hades_id)
    print(f"rows before={before} after={after}")
    assert before == after

    print("\n=== commit: malformed payload is a readable 400 ===")
    for payload in ([], {"items": []}, {"items": [{"game_id": hades_id, "paid_amount": "-1"}]}):
        response = client.post("/api/purchases/import/commit", json=payload)
        print("payload", payload, "->", response.status_code)
        assert response.status_code == 400

    print("\n=== cleanup ===")
    cleanup()
    print("done")
    print("\nall S9-2 checks passed (real database, SIMULATED samples)")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as exc:
        print(f"CHECK FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1)

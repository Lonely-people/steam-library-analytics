# 使用测试数据验证 purchase import api 相关行为与边界条件。
"""API tests for the purchase-import endpoints.

Database reads are monkeypatched so these run without a live server; the
commit path against the real database is covered by
``tests/purchases_import_check.py``.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from app import create_app
from services import purchase_import_service as svc

FIXTURES = Path(__file__).parent / "fixtures" / "purchase_import"


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(
        svc,
        "load_game_options",
        lambda: [svc.GameOption(1, "Hades", 1145360, "steam", False, False)],
    )
    monkeypatch.setattr(svc, "load_existing_fingerprints", list)
    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()


# --- template download ------------------------------------------------------


def test_csv_template_download(client):
    response = client.get("/api/purchases/import/template")
    assert response.status_code == 200
    assert "text/csv" in response.headers["Content-Type"]
    assert "attachment" in response.headers["Content-Disposition"]
    body = response.data
    assert body.startswith(b"\xef\xbb\xbf")
    assert b"steam_appid,game_name,purchase_date" in body


def test_json_template_download(client):
    response = client.get("/api/purchases/import/template?format=json")
    assert response.status_code == 200
    assert "application/json" in response.headers["Content-Type"]
    payload = json.loads(response.data)
    assert payload["items"] == []
    assert "game_name" in payload["_fields"]


def test_template_rejects_unknown_format(client):
    response = client.get("/api/purchases/import/template?format=xml")
    assert response.status_code == 400
    assert "csv or json" in response.get_json()["error"]


# --- preview: JSON body -----------------------------------------------------


def test_preview_accepts_json_body(client):
    response = client.post(
        "/api/purchases/import/preview",
        json={
            "content": "game_name,paid_amount\nHades,46.00\n",
            "source_hint": "csv",
        },
    )
    assert response.status_code == 200, response.get_json()
    payload = response.get_json()
    assert payload["detected_format"] == "csv"
    assert payload["summary"]["total_parsed"] == 1
    item = payload["items"][0]
    assert item["matched_game_id"] == 1
    assert item["selected"] is True


def test_preview_rejects_missing_content(client):
    response = client.post("/api/purchases/import/preview", json={"source_hint": "csv"})
    assert response.status_code == 400


def test_preview_rejects_unknown_source_hint(client):
    response = client.post(
        "/api/purchases/import/preview",
        json={"content": "game_name,paid_amount\nHades,1\n", "source_hint": "pdf"},
    )
    assert response.status_code == 400
    assert "source_hint" in response.get_json()["error"]


def test_preview_reports_parse_errors_as_400(client):
    response = client.post(
        "/api/purchases/import/preview",
        json={"content": "game_name,paid_amount\n,1\n", "source_hint": "csv"},
    )
    assert response.status_code == 400
    assert "row 1" in response.get_json()["error"]


# --- preview: multipart upload ---------------------------------------------


def test_preview_accepts_html_upload(client):
    data = {
        "source_hint": "steam_html",
        "file": (
            io.BytesIO((FIXTURES / "steam_history_en.html").read_bytes()),
            "history.html",
        ),
    }
    response = client.post(
        "/api/purchases/import/preview", data=data, content_type="multipart/form-data"
    )
    assert response.status_code == 200, response.get_json()
    payload = response.get_json()
    assert payload["detected_format"] == "steam_html"
    assert payload["summary"]["skipped_non_game_count"] == 2


def test_preview_accepts_pasted_form_text(client):
    response = client.post(
        "/api/purchases/import/preview",
        data={
            "source_hint": "text",
            "content": "Date\tItems\tType\tTotal\n8 Jun, 2025\tHades\tPurchase\t¥ 46.00\n",
        },
    )
    assert response.status_code == 200, response.get_json()
    assert response.get_json()["items"][0]["raw_title"] == "Hades"


def test_preview_rejects_non_utf8_upload(client):
    data = {
        "file": (io.BytesIO(b"\xff\xfe\x00H"), "history.html"),
    }
    response = client.post(
        "/api/purchases/import/preview", data=data, content_type="multipart/form-data"
    )
    assert response.status_code == 400
    assert "UTF-8" in response.get_json()["error"]


# --- commit -----------------------------------------------------------------


def test_commit_rejects_non_object_body(client):
    response = client.post("/api/purchases/import/commit", json=["nope"])
    assert response.status_code == 400


def test_commit_rejects_empty_items(client):
    response = client.post("/api/purchases/import/commit", json={"items": []})
    assert response.status_code == 400


def test_commit_rejects_invalid_item_before_database(client):
    response = client.post(
        "/api/purchases/import/commit",
        json={"items": [{"game_id": 1, "paid_amount": "-2"}]},
    )
    assert response.status_code == 400
    assert "item 1" in response.get_json()["error"]


def test_commit_returns_acquisition_counts(client, monkeypatch):
    monkeypatch.setattr(
        svc,
        "commit_import",
        lambda items: {
            "imported_count": len(items),
            "updated_complete_games": 1,
            "updated_acquisition_count": 1,
            "updated_paid_count": 1,
            "updated_gift_count": 0,
        },
    )
    response = client.post(
        "/api/purchases/import/commit",
        json={"items": [{"game_id": 1, "paid_amount": "46.00"}]},
    )
    assert response.status_code == 201
    assert response.get_json()["updated_acquisition_count"] == 1

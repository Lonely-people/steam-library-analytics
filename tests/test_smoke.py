# 使用测试数据验证 smoke 相关行为与边界条件。
"""Smoke test: the Flask app can be created and serves the library page."""

import pytest

from app import create_app


@pytest.fixture()
def client():
    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()


def test_root_redirects_to_library(client):
    response = client.get("/")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/library")


def test_library_page_renders(client):
    response = client.get("/library")
    assert response.status_code == 200
    assert b"library.js" in response.data
    assert b"i18n.js" in response.data


def test_health_endpoint_returns_ok(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.get_json()["status"] == "ok"


def test_api_returns_503_when_database_is_not_configured(client, monkeypatch):
    """A fresh clone with placeholders must get an actionable error, not data
    from whichever database the placeholder happens to name."""
    from database.db import DatabaseConfigError
    from services import game_service

    def unconfigured(**_kwargs):
        raise DatabaseConfigError("DB_NAME still contains the placeholder")

    monkeypatch.setattr(game_service, "list_games", unconfigured)

    response = client.get("/api/games")

    assert response.status_code == 503
    body = response.get_json()
    assert body["error_code"] == "db_not_configured"
    assert "README" in body["error"]

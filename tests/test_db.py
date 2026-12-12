# 使用测试数据验证 db 相关行为与边界条件。
"""Unit tests for the database helpers that do not need a live server."""

import psycopg2
import pytest

from database import db


def _set_valid_config(monkeypatch) -> None:
    """Give Config real-looking values so validate_config() passes."""
    monkeypatch.setattr(db.Config, "DB_NAME", "steam_library_alice", raising=False)
    monkeypatch.setattr(db.Config, "DB_USER", "steam_app_alice", raising=False)


def test_connection_params_include_sslmode_and_timeout(monkeypatch):
    _set_valid_config(monkeypatch)
    monkeypatch.setattr(db.Config, "DB_HOST", "127.0.0.1", raising=False)
    monkeypatch.setattr(db.Config, "DB_PORT", 15432, raising=False)
    monkeypatch.setattr(db.Config, "DB_PASSWORD", "super-secret", raising=False)

    params = db.connection_params()

    assert params["host"] == "127.0.0.1"
    assert params["port"] == 15432
    assert params["sslmode"] == db.Config.DB_SSLMODE
    assert params["connect_timeout"] == db.CONNECT_TIMEOUT_SECONDS


def test_describe_target_never_contains_password(monkeypatch):
    monkeypatch.setattr(db.Config, "DB_USER", "steam_app", raising=False)
    monkeypatch.setattr(db.Config, "DB_HOST", "127.0.0.1", raising=False)
    monkeypatch.setattr(db.Config, "DB_PORT", 15432, raising=False)
    monkeypatch.setattr(db.Config, "DB_NAME", "steam_library", raising=False)
    monkeypatch.setattr(db.Config, "DB_PASSWORD", "super-secret", raising=False)

    text = db.describe_target()

    assert "steam_app@127.0.0.1:15432/steam_library" == text
    assert "super-secret" not in text


def test_get_connection_passes_no_password_in_error_text(monkeypatch):
    # Point at a closed local port so psycopg2 fails quickly and confirm the
    # error we surface never contains the configured password.
    _set_valid_config(monkeypatch)
    monkeypatch.setattr(db.Config, "DB_HOST", "127.0.0.1", raising=False)
    monkeypatch.setattr(db.Config, "DB_PORT", 1, raising=False)
    monkeypatch.setattr(db.Config, "DB_PASSWORD", "super-secret", raising=False)

    try:
        db.get_connection()
    except psycopg2.OperationalError as exc:
        assert "super-secret" not in str(exc)
    else:
        raise AssertionError("expected a connection failure on a closed port")


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("DB_NAME", ""),
        ("DB_USER", ""),
        ("DB_NAME", "   "),
        ("DB_NAME", "steam_library_change_me"),
        ("DB_USER", "steam_app_change_me"),
        ("DB_NAME", "REPLACE_ME"),
        ("DB_USER", "replace_me"),
    ],
)
def test_validate_config_rejects_missing_or_placeholder(monkeypatch, variable, value):
    _set_valid_config(monkeypatch)
    monkeypatch.setattr(db.Config, variable, value, raising=False)

    with pytest.raises(db.DatabaseConfigError) as excinfo:
        db.validate_config()

    assert variable in str(excinfo.value)


def test_validate_config_rejects_placeholder_password(monkeypatch):
    _set_valid_config(monkeypatch)
    monkeypatch.setattr(db.Config, "DB_PASSWORD", "REPLACE_ME", raising=False)

    with pytest.raises(db.DatabaseConfigError) as excinfo:
        db.validate_config()

    assert "DB_PASSWORD" in str(excinfo.value)


def test_validate_config_allows_empty_password(monkeypatch):
    # Empty password is valid for trust authentication; only a literal
    # placeholder is refused.
    _set_valid_config(monkeypatch)
    monkeypatch.setattr(db.Config, "DB_PASSWORD", "", raising=False)

    db.validate_config()


def test_validate_config_accepts_explicit_values(monkeypatch):
    _set_valid_config(monkeypatch)
    monkeypatch.setattr(db.Config, "DB_PASSWORD", "a-real-password", raising=False)

    db.validate_config()


def test_validate_config_error_never_contains_password(monkeypatch):
    monkeypatch.setattr(db.Config, "DB_NAME", "", raising=False)
    monkeypatch.setattr(db.Config, "DB_PASSWORD", "super-secret", raising=False)

    with pytest.raises(db.DatabaseConfigError) as excinfo:
        db.validate_config()

    assert "super-secret" not in str(excinfo.value)


def test_connection_params_validates_before_connecting(monkeypatch):
    # An invalid configuration must fail before psycopg2 is ever reached, so
    # a fresh clone cannot silently open another deployment's database.
    _set_valid_config(monkeypatch)
    monkeypatch.setattr(db.Config, "DB_NAME", "steam_library_change_me", raising=False)

    def fail_connect(*_args, **_kwargs):
        raise AssertionError("psycopg2.connect must not be called")

    monkeypatch.setattr(db.psycopg2, "connect", fail_connect)

    with pytest.raises(db.DatabaseConfigError):
        db.get_connection()

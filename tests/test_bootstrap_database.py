# 使用测试数据验证 bootstrap database 相关行为与边界条件。
from unittest.mock import MagicMock, patch

import psycopg2
import pytest
from dotenv import dotenv_values

from scripts.bootstrap_database import bootstrap, remote_sql


def test_bootstrap_creates_schema_and_private_config(tmp_path):
    business = MagicMock()
    target = tmp_path / ".env"
    with patch("scripts.bootstrap_database.remote_sql", side_effect=["0", "", ""]) as remote, patch(
        "scripts.bootstrap_database.psycopg2.connect", return_value=business
    ):
        bootstrap(15432, "alice@ecs", "gauss", 5432, "new_db", "new_user", "p@ss word", target)
    assert remote.call_count == 3
    assert business.cursor.return_value.__enter__.return_value.execute.call_count == 1
    config = dotenv_values(target)
    assert config["DB_NAME"] == "new_db"
    assert config["DB_PASSWORD"] == "p@ss word"
    assert target.stat().st_mode & 0o777 == 0o600


def test_existing_database_or_role_stops_before_creation(tmp_path):
    with patch("scripts.bootstrap_database.remote_sql", return_value="1") as remote, pytest.raises(
        RuntimeError, match="已存在"
    ):
        bootstrap(15432, "ecs", "gauss", 5432, "new_db", "new_user", "pw", tmp_path / ".env")
    assert remote.call_count == 1
    assert not (tmp_path / ".env").exists()


def test_failure_reports_partial_state_without_secrets(tmp_path):
    with patch("scripts.bootstrap_database.remote_sql", side_effect=["0", "", RuntimeError("failed")]), pytest.raises(
        RuntimeError
    ) as error:
        bootstrap(15432, "ecs", "gauss", 5432, "new_db", "new_user", "pw", tmp_path / ".env")
    assert "账号 new_user" in str(error.value)
    assert not (tmp_path / ".env").exists()


def test_existing_env_prevents_any_connection(tmp_path):
    target = tmp_path / ".env"
    target.write_text("existing")
    with patch("scripts.bootstrap_database.remote_sql") as remote, pytest.raises(ValueError):
        bootstrap(15432, "ecs", "gauss", 5432, "new_db", "new_user", "pw", target)
    remote.assert_not_called()
    assert target.read_text() == "existing"


def test_remote_sql_uses_stdin_and_hides_errors():
    process = MagicMock(returncode=1, stderr="secret password", stdout="")
    with patch("scripts.bootstrap_database.subprocess.run", return_value=process) as run, pytest.raises(
        RuntimeError
    ) as error:
        remote_sql("ecs", "gauss", 5432, "secret password")
    assert "secret" not in str(error.value)
    assert "secret password" not in str(run.call_args.args[0])
    assert run.call_args.kwargs["input"] == "secret password\n"
    assert "--user omm" in run.call_args.args[0][-1]


def test_business_connection_failure_keeps_config_absent(tmp_path):
    with patch("scripts.bootstrap_database.remote_sql", side_effect=["0", "", ""]), patch(
        "scripts.bootstrap_database.psycopg2.connect", side_effect=psycopg2.Error("secret")
    ), pytest.raises(RuntimeError) as error:
        bootstrap(15432, "ecs", "gauss", 5432, "new_db", "new_user", "pw", tmp_path / ".env")
    assert "数据库 new_db" in str(error.value)
    assert "secret" not in str(error.value)
    assert not (tmp_path / ".env").exists()

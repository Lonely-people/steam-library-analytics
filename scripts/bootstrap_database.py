# 交互式初始化独立数据库和业务账户，并生成私有配置。
"""Create a personal openGauss database over an existing local SSH tunnel."""

import getpass
import json
import re
import secrets
import shlex
import subprocess
import sys
from pathlib import Path

import psycopg2

ROOT = Path(__file__).resolve().parent.parent
NAME = re.compile(r"[a-z][a-z0-9_]{0,62}\Z")


def identifier(prompt):
    value = input(prompt).strip()
    if not NAME.fullmatch(value) or "change_me" in value:
        raise ValueError("名称须以小写字母开头，只含小写字母、数字或下划线，最多 63 位。")
    return value


# 通过标准输入传递 SQL，避免将敏感语句放入远程命令参数。
def remote_sql(target, container, db_port, statement):
    """Run gsql as container OS user omm; SQL travels through SSH stdin."""
    command = shlex.join(["docker", "exec", "-i", "--user", "omm", container,
                          "bash", "-lc", f"gsql -X -q -A -t -v ON_ERROR_STOP=1 -d postgres -p {db_port}"])
    result = subprocess.run(
        ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "--", target, command],
        input=statement + "\n", text=True, capture_output=True, timeout=60, check=False,
    )
    if result.returncode:
        # gsql diagnostics can include the SQL statement and its password.
        raise RuntimeError("SSH、Docker 或 gsql 执行失败；详细输出已隐藏以保护密码。")
    return result.stdout.strip()


def bootstrap(port, target, container, db_port, database, user, password, env_path):
    """Provision once; report partial completion without deleting anything."""
    if env_path.exists():
        raise ValueError(".env 已存在；为避免覆盖，初始化已停止。")
    completed = []
    try:
        # Names are restricted by main() before being included in SQL.
        if not NAME.fullmatch(database) or not NAME.fullmatch(user):
            raise ValueError("数据库或账号名称不合法。")
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}", container):
            raise ValueError("容器名称不合法。")
        if not re.fullmatch(r"[a-zA-Z0-9_.@-]+", target) or target.startswith("-"):
            raise ValueError("SSH 目标不合法。")
        if not 1 <= db_port <= 65535:
            raise ValueError("容器内端口不合法。")
        exists = remote_sql(target, container, db_port,
            f"SELECT (SELECT count(*) FROM pg_database WHERE datname = '{database}') + "
            f"(SELECT count(*) FROM pg_roles WHERE rolname = '{user}');")
        if exists != "0":
            raise ValueError("数据库或业务账号已存在，或检查结果异常；未复用或修改。")
        # gsql receives an E-string literal, so escape both backslashes and
        # quotes before placing the password in the statement sent on stdin.
        escaped = password.replace("\\", "\\\\").replace("'", "''")
        remote_sql(target, container, db_port,
                   f"CREATE USER \"{user}\" IDENTIFIED BY E'{escaped}';")
        completed.append(f"账号 {user}")
        remote_sql(target, container, db_port,
                   f"CREATE DATABASE \"{database}\" OWNER = \"{user}\" DBCOMPATIBILITY = 'A';")
        completed.append(f"数据库 {database}")
        # Connect through the existing tunnel as the new role so it owns the
        # schema objects, rather than creating them as the administrator.
        business = psycopg2.connect(host="127.0.0.1", port=port, dbname=database,
                                    user=user, password=password, connect_timeout=10,
                                    sslmode="prefer")
        try:
            with business, business.cursor() as cur:
                cur.execute((ROOT / "database/schema.sql").read_text(encoding="utf-8"))
            completed.append("steam schema 和表")
        finally:
            business.close()
        template = (ROOT / ".env.example").read_text(encoding="utf-8")
        values = {"DB_PORT": str(port), "DB_NAME": database, "DB_USER": user,
                  "DB_PASSWORD": password, "FLASK_SECRET_KEY": secrets.token_hex(32)}
        lines = []
        # JSON string quoting preserves characters such as spaces and quotes
        # when the generated values are read back from the dotenv file.
        for line in template.splitlines():
            key = line.partition("=")[0]
            lines.append(f"{key}={json.dumps(values[key], ensure_ascii=False)}"
                         if key in values else line)
        # Exclusive creation prevents overwriting a file created during setup.
        with open(env_path, "x", encoding="utf-8", opener=_private_opener) as output:
            output.write("\n".join(lines) + "\n")
        completed.append("本地 .env")
    except (ValueError, RuntimeError, OSError, psycopg2.Error, subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
        # DB errors can contain SQL text or credentials; never print them.
        detail = str(exc) if isinstance(exc, (ValueError, RuntimeError)) else type(exc).__name__
        raise RuntimeError(f"初始化停止：{detail}。已完成：{', '.join(completed) or '无'}。"
                           "网络中断时对象状态可能不确定；未自动删除任何对象，请由管理员检查后处理。") from None


# 以受限权限创建配置文件，避免泄露数据库凭据。
def _private_opener(path, flags):
    import os
    # The generated environment file contains the database password and
    # session secret; request owner-only permissions when creating it.
    return os.open(path, flags, 0o600)


def main():
    print("请先建立 SSH 隧道，并确保 SSH 密钥或代理可无交互登录 ECS。")
    try:
        port = int(input("本地隧道端口 [15432]: ").strip() or "15432")
        if not 1 <= port <= 65535:
            raise ValueError("端口必须在 1 到 65535 之间。")
        target = input("SSH 目标（用户名@主机或 SSH 别名）: ").strip()
        container = input("openGauss 容器名: ").strip()
        db_port = int(input("容器内数据库端口: ").strip())
        database = identifier("新数据库名: ")
        user = identifier("新业务账号名: ")
        if database == user:
            raise ValueError("数据库名和业务账号名请使用不同名称。")
        if (ROOT / ".env").exists():
            raise ValueError(".env 已存在；为避免覆盖，初始化已停止。")
        password = getpass.getpass("新业务账号密码: ")
        if not password or password != getpass.getpass("再次输入业务账号密码: "):
            raise ValueError("业务账号密码为空或两次输入不一致。")
        if "${" in password or any(ord(c) < 32 or ord(c) == 127 for c in password):
            raise ValueError("业务密码不能包含 ${ 或换行符，以免配置解析改变密码。")
        print(f"将在 {target} 的容器 {container}:{db_port} 创建数据库 {database} 和账号 {user}；")
        print(f"随后通过 127.0.0.1:{port} 建表。请确认 SSH 隧道指向同一实例。")
        if input("确认目标实例和操作（输入 yes 继续）: ").strip() != "yes":
            print("已取消；没有创建对象。")
            return 1
        bootstrap(port, target, container, db_port, database, user, password, ROOT / ".env")
        print("初始化完成：业务账号已建表，配置已写入 .env。")
        return 0
    except (ValueError, RuntimeError, EOFError, KeyboardInterrupt) as exc:
        print(f"初始化未完成：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

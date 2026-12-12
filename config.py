# 集中读取运行配置；敏感值来自环境变量，不写入前端。
"""Application configuration, read from environment variables with safe defaults."""

import os
import secrets

from dotenv import load_dotenv

load_dotenv()

# 占位密钥会使所有会话容易被伪造，因此与空值一样使用进程级随机密钥。
# 重启后登录状态会失效，这对本地使用是可以接受的。
_PLACEHOLDER_SECRET = "REPLACE_ME"


def resolve_secret_key() -> str:
    """Return the configured session key, or a per-process random fallback.

    This is read at app creation time (not class-definition time) so a new
    process or a test that sets the environment before creating the app sees
    the configured value. A configured-but-placeholder key is ignored because
    it would make every session forgeable.
    """
    configured = (os.environ.get("FLASK_SECRET_KEY") or "").strip()
    if configured and configured != _PLACEHOLDER_SECRET:
        return configured
    return secrets.token_hex(32)


def _get_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


class Config:
    """Flask and external service settings for local development."""

    FLASK_HOST = os.environ.get("FLASK_HOST", "127.0.0.1")
    FLASK_PORT = _get_int("FLASK_PORT", 5000)
    FLASK_DEBUG = os.environ.get("FLASK_DEBUG", "false").lower() == "true"

    DB_HOST = os.environ.get("DB_HOST", "127.0.0.1")
    DB_PORT = _get_int("DB_PORT", 15432)
    # 不提供默认数据库或角色，避免新克隆的项目误连开发者的数据库。
    # database/db.py 的 validate_config() 要求显式设置后才允许连接。
    DB_NAME = os.environ.get("DB_NAME", "")
    DB_USER = os.environ.get("DB_USER", "")
    DB_PASSWORD = os.environ.get("DB_PASSWORD", "")
    DB_SSLMODE = os.environ.get("DB_SSLMODE", "prefer")

    STEAM_API_KEY = os.environ.get("STEAM_API_KEY", "")
    STEAM_ID64 = os.environ.get("STEAM_ID64", "")
    STEAM_HTTP_TIMEOUT = _get_int("STEAM_HTTP_TIMEOUT", 20)

    # 此值供测试和类型标注使用；实际应用创建时调用 resolve_secret_key()，
    # 以便读取 create_app 之前对环境变量的修改。
    FLASK_SECRET_KEY = resolve_secret_key()
    # 空值表示从传入请求推导 OpenID 的 return_to。
    APP_BASE_URL = (os.environ.get("APP_BASE_URL") or "").strip()
    STEAM_OPENID_URL = "https://steamcommunity.com/openid/login"

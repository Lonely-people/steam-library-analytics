# 构造并验证 Steam OpenID 断言，不处理用户密码。
"""构造 Steam OpenID 2.0 登录地址并验证回调。

只使用官方 OpenID 2.0 端点。应用不会接触用户的 Steam 密码或 Cookie；
收到签名断言后通过 Steam 的 ``check_authentication`` 接口验证真实性。

安全规则：

* ``openid.mode`` 必须为 ``id_res``，返回的 ``return_to`` 必须与发送的
  地址完全一致，地址中包含每次登录专用的随机值。
* ``openid.claimed_id`` 必须严格符合
  ``https://steamcommunity.com/openid/id/<17-digit steamid64>``。
* 将断言发回 Steam 验证签名，并要求 ``text/plain`` 响应含有
  ``is_valid:true`` 行。
"""

from __future__ import annotations

import re
from urllib.parse import urlencode

import requests

from config import Config

OPENID_NAMESPACE = "http://specs.openid.net/auth/2.0"
OPENID_IDENTIFIER_SELECT = "http://specs.openid.net/auth/2.0/identifier_select"
STEAM_OPENID_CLAIMED_PREFIX = "https://steamcommunity.com/openid/id/"

# Steam 账户的 SteamID64 恰好是 17 位十进制数字。
_STEAM_ID64_RE = re.compile(r"^\d{17}$")


class SteamOpenIDError(Exception):
    """OpenID 请求与回调无法信任时抛出。"""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def build_login_url(return_to: str, realm: str, nonce: str) -> str:
    """构造将浏览器重定向到 Steam 的地址。"""
    params = {
        "openid.ns": OPENID_NAMESPACE,
        "openid.mode": "checkid_setup",
        "openid.return_to": return_to,
        "openid.realm": realm,
        "openid.identity": OPENID_IDENTIFIER_SELECT,
        "openid.claimed_id": OPENID_IDENTIFIER_SELECT,
        "openid.nonce": nonce,
    }
    return f"{Config.STEAM_OPENID_URL}?{urlencode(params)}"


def build_return_to(base_url: str, nonce: str, next_path: str | None = None) -> str:
    """将随机值和可选的后续路径附加到回调地址。

    Steam 不保证返回自定义 ``openid.nonce`` 字段，因此将随机值放入
    ``return_to``，以确保回调时带回。
    """
    params = {"state": nonce}
    if next_path:
        params["next"] = next_path
    return f"{base_url.rstrip('/')}/auth/steam/callback?{urlencode(params)}"


def _extract_steam_id64(claimed_id: str) -> str:
    if not claimed_id.startswith(STEAM_OPENID_CLAIMED_PREFIX):
        raise SteamOpenIDError("Unexpected OpenID identity provider")
    steam_id64 = claimed_id[len(STEAM_OPENID_CLAIMED_PREFIX):]
    if not _STEAM_ID64_RE.match(steam_id64):
        raise SteamOpenIDError("Invalid SteamID64 in OpenID response")
    return steam_id64


def _is_valid_reply(body: str) -> bool:
    """检查 ``check_authentication`` 返回的 ``is_valid`` 字段。"""
    for line in body.splitlines():
        key, _, value = line.partition(":")
        if key.strip().lower() == "is_valid":
            return value.strip().lower() == "true"
    return False


# 核对回调地址、随机状态和 Steam 验签结果后才接受身份。
def verify_callback(
    args: dict[str, str],
    expected_return_to: str,
    expected_nonce: str,
    timeout: int | None = None,
) -> str:
    """验证 OpenID 回调并返回通过认证的 SteamID64。

    ``args`` 是回调请求的查询参数映射。参数不匹配或签名验证失败时
    抛出 SteamOpenIDError。
    """
    if args.get("openid.mode") != "id_res":
        raise SteamOpenIDError("OpenID response is not a verification result")

    if not expected_return_to or args.get("openid.return_to") != expected_return_to:
        raise SteamOpenIDError("OpenID return_to does not match")

    # 如果 Steam 返回随机值，它必须与会话中保存的值一致。
    echoed_nonce = args.get("openid.nonce")
    if echoed_nonce is not None and echoed_nonce != expected_nonce:
        raise SteamOpenIDError("OpenID nonce does not match this session")

    steam_id64 = _extract_steam_id64(args.get("openid.claimed_id", ""))

    # 纵深防御：签名必须覆盖本次检查依赖的所有字段，不能接受遗漏身份的签名。
    signed = (args.get("openid.signed") or "").split(",")
    for required in ("claimed_id", "return_to", "identity"):
        if required not in signed:
            raise SteamOpenIDError("OpenID assertion omits a required signed field")

    # 使用配置的 Steam 端点验签，而非回调提供的地址；只转发 OpenID 字段并修改模式。
    verification = {key: value for key, value in args.items() if key.startswith("openid.")}
    verification["openid.mode"] = "check_authentication"

    try:
        response = requests.post(
            Config.STEAM_OPENID_URL,
            data=verification,
            timeout=timeout or Config.STEAM_HTTP_TIMEOUT,
        )
    except requests.RequestException as exc:
        raise SteamOpenIDError(
            f"OpenID verification request failed ({type(exc).__name__})"
        ) from exc

    if response.status_code >= 400:
        raise SteamOpenIDError("Steam rejected the OpenID verification request")
    if not _is_valid_reply(response.text):
        raise SteamOpenIDError("Steam could not verify the OpenID signature")

    return steam_id64

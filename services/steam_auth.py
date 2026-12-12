"""Steam OpenID 2.0 login: URL construction and callback verification.

Only the official OpenID 2.0 endpoint is used. The application never sees
the user's Steam password or cookies; it receives a signed assertion whose
authenticity is confirmed by Steam's ``check_authentication`` call.

Security rules enforced here:

* ``openid.mode`` must be ``id_res`` and the returned ``return_to`` must be
  exactly the URL we sent, which embeds a per-login nonce.
* ``openid.claimed_id`` must be exactly
  ``https://steamcommunity.com/openid/id/<17-digit steamid64>``.
* The signature is verified by posting the assertion back to Steam and
  requiring a ``is_valid:true`` line in a ``text/plain`` reply.
"""

from __future__ import annotations

import re
from urllib.parse import urlencode

import requests

from config import Config

OPENID_NAMESPACE = "http://specs.openid.net/auth/2.0"
OPENID_IDENTIFIER_SELECT = "http://specs.openid.net/auth/2.0/identifier_select"
STEAM_OPENID_CLAIMED_PREFIX = "https://steamcommunity.com/openid/id/"

# A Steam account's SteamID64 is exactly 17 decimal digits.
_STEAM_ID64_RE = re.compile(r"^\d{17}$")


class SteamOpenIDError(Exception):
    """Raised when the OpenID round trip cannot be trusted."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def build_login_url(return_to: str, realm: str, nonce: str) -> str:
    """Build the redirect URL that sends the browser to Steam."""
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
    """Attach the nonce (and optional next path) to the callback URL.

    The nonce travels inside ``return_to`` so it comes back even though
    Steam does not guarantee echoing a custom ``openid.nonce`` field.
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
    """``check_authentication`` returns ``is_valid:true``/``is_valid:false``."""
    for line in body.splitlines():
        key, _, value = line.partition(":")
        if key.strip().lower() == "is_valid":
            return value.strip().lower() == "true"
    return False


def verify_callback(
    args: dict[str, str],
    expected_return_to: str,
    expected_nonce: str,
    timeout: int | None = None,
) -> str:
    """Validate an OpenID callback and return the authenticated SteamID64.

    ``args`` is the plain query mapping from the callback request. Raises
    SteamOpenIDError on any mismatch or failed signature check.
    """
    if args.get("openid.mode") != "id_res":
        raise SteamOpenIDError("OpenID response is not a verification result")

    if not expected_return_to or args.get("openid.return_to") != expected_return_to:
        raise SteamOpenIDError("OpenID return_to does not match")

    # If Steam echoed our nonce, it must agree with the session copy.
    echoed_nonce = args.get("openid.nonce")
    if echoed_nonce is not None and echoed_nonce != expected_nonce:
        raise SteamOpenIDError("OpenID nonce does not match this session")

    steam_id64 = _extract_steam_id64(args.get("openid.claimed_id", ""))

    # Defense in depth: the assertion must cover the fields this check
    # relies on. Steam signs all of them, but a misbehaving provider that
    # left the identity out of the signature must not pass.
    signed = (args.get("openid.signed") or "").split(",")
    for required in ("claimed_id", "return_to", "identity"):
        if required not in signed:
            raise SteamOpenIDError("OpenID assertion omits a required signed field")

    # Verify with the configured Steam endpoint, not a URL supplied by the
    # callback. Forward only OpenID fields and change mode for verification.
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

# 封装 Steam 公共接口、响应校验和错误分类。
"""Steam Web API adapter for the owned-games and player-summary endpoints.

Only the public endpoints are used; the API key never appears in exceptions,
logs or returned error text. The adapter returns plain data and raises
typed errors so callers (sync service, HTTP routes) can decide the response.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import requests

from config import Config

STEAM_OWNED_GAMES_URL = "https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/"
STEAM_PLAYER_SUMMARIES_URL = "https://api.steampowered.com/ISteamUser/GetPlayerSummaries/v2/"
STEAM_PLAYER_ACHIEVEMENTS_URL = (
    "https://api.steampowered.com/ISteamUserStats/GetPlayerAchievements/v1/"
)
STEAM_APP_DETAILS_URL = "https://store.steampowered.com/api/appdetails"

# Steam returns 403 for a private profile and also for a key without access.
PRIVATE_PROFILE_STATUS = 403


class SteamAPIError(Exception):
    """Base class for Steam adapter failures."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class SteamConfigError(SteamAPIError):
    """Raised when the API key or SteamID64 is missing."""


class SteamAuthError(SteamAPIError):
    """Raised when Steam rejects the key or the profile is not visible."""


class SteamAPIKeyRejectedError(SteamAuthError):
    """Raised when Steam explicitly rejects the application API key."""


class SteamNetworkError(SteamAPIError):
    """Raised on timeouts or transport failures."""


class SteamResponseError(SteamAPIError):
    """Raised when the payload does not match the expected shape."""


class SteamRateLimitError(SteamAPIError):
    """Raised when the store API answers HTTP 429; callers must stop the batch."""


# Official Steam store genre ids mapped to the bilingual dictionary the
# app stores. The store's ``genres`` list is authored by Valve, so Chinese
# and English names are fixed here rather than requested per language.
STEAM_GENRES: dict[int, tuple[str, str]] = {
    1: ("动作", "Action"),
    2: ("策略", "Strategy"),
    3: ("角色扮演", "RPG"),
    4: ("休闲", "Casual"),
    9: ("竞速", "Racing"),
    18: ("体育", "Sports"),
    23: ("独立", "Indie"),
    25: ("冒险", "Adventure"),
    28: ("模拟", "Simulation"),
    29: ("大型多人在线", "Massively Multiplayer"),
    37: ("免费开玩", "Free to Play"),
    50: ("成人", "Adult"),
    51: ("动画与建模", "Animation & Modeling"),
    52: ("音频制作", "Audio Production"),
    53: ("设计", "Design & Illustration"),
    54: ("教育", "Education"),
    55: ("照片编辑", "Photo Editing"),
    56: ("软件开发", "Software Training"),
    57: ("工具", "Utilities"),
    58: ("视频制作", "Video Production"),
    59: ("网页制作", "Web Publishing"),
    60: ("游戏开发", "Game Development"),
    70: ("抢先体验", "Early Access"),
}


@dataclass(frozen=True)
class OwnedGame:
    """One game from the GetOwnedGames response."""

    appid: int
    name: str | None
    playtime_forever: int
    img_icon_url: str | None = None

    @property
    def play_minutes(self) -> int:
        """Playtime in minutes; Steam already reports minutes."""
        return self.playtime_forever


@dataclass(frozen=True)
class OwnedGamesResult:
    """Parsed result plus the raw game count reported by Steam."""

    games: list[OwnedGame]
    steam_reported_count: int | None = field(default=None)


@dataclass(frozen=True)
class PlayerSummary:
    """Public profile fields for one Steam account."""

    steam_id64: str
    persona_name: str | None
    avatar_url: str | None
    profile_url: str | None
    community_visibility_state: int | None


@dataclass(frozen=True)
class StoreGenre:
    """One store genre, with both display languages."""

    steam_genre_id: str
    name_zh: str
    name_en: str


@dataclass(frozen=True)
class AppDetails:
    """Store metadata used to enrich an existing game row."""

    appid: int
    developer: str | None
    is_free_to_play: bool | None
    genres: list[StoreGenre]
    available: bool = True


@dataclass(frozen=True)
class PlayerAchievements:
    """Achievement progress for one Steam app; total == 0 means no achievements."""

    appid: int
    unlocked: int
    total: int
    has_achievements: bool = True


def _resolved_steam_id(steam_id64: str | None) -> str:
    """Prefer an explicit id (from login), else the configured fallback."""
    return (steam_id64 or Config.STEAM_ID64 or "").strip()


def configured_steam_id() -> str | None:
    """Return the usable fallback SteamID64, or None.

    The ``.env.example`` placeholder counts as "not configured", matching the
    adapter's own check, so callers do not treat a placeholder as a real id.
    """
    value = (Config.STEAM_ID64 or "").strip()
    if not value or value == "REPLACE_ME":
        return None
    return value


# 请求游戏名称和已玩过的免费游戏，未玩免费游戏仍可能缺失。
def build_params(steam_id64: str | None = None) -> dict[str, str]:
    """Request parameters for GetOwnedGames."""
    return {
        "key": Config.STEAM_API_KEY,
        "steamid": _resolved_steam_id(steam_id64),
        "include_appinfo": "true",
        "include_played_free_games": "true",
        "format": "json",
    }


def _ensure_configured(steam_id64: str | None = None) -> None:
    key = (Config.STEAM_API_KEY or "").strip()
    steamid = _resolved_steam_id(steam_id64)
    if not key or key == "REPLACE_ME":
        raise SteamConfigError("Steam API key is not configured")
    if not steamid or steamid == "REPLACE_ME":
        raise SteamConfigError("SteamID64 is not configured")


# 校验 Steam 响应结构，隐私受限或缺失数据不能视为完整游戏库。
def parse_owned_games(payload: Any) -> OwnedGamesResult:
    """Validate and convert a GetOwnedGames JSON payload.

    A missing ``response`` object, or one with neither ``games`` nor
    ``game_count``, is an error. A response with ``game_count`` but no
    ``games`` field is accepted as an empty list.
    """
    if not isinstance(payload, dict):
        raise SteamResponseError("Steam response is not a JSON object")

    response = payload.get("response")
    if not isinstance(response, dict):
        raise SteamResponseError("Steam response is missing the 'response' object")

    if not response:
        # Steam answers HTTP 200 with {"response": {}} when the profile's
        # game details are not public; surface it as an auth/privacy failure
        # so the UI can tell the user to change the privacy setting, rather
        # than a generic sync error.
        raise SteamAuthError(
            "Steam returned no game data; the profile's game-details "
            "privacy is likely not public"
        )

    if "game_count" not in response and "games" not in response:
        raise SteamResponseError("Steam response has neither 'games' nor 'game_count'")

    # Steam may omit the list when a count is present; an empty result is
    # handled by the sync service without deleting existing local games.
    raw_games = response.get("games", [])
    if not isinstance(raw_games, list):
        raise SteamResponseError("Steam 'games' field is not a list")

    games: list[OwnedGame] = []
    for item in raw_games:
        if not isinstance(item, dict):
            raise SteamResponseError("Steam 'games' entry is not an object")
        appid = item.get("appid")
        if not isinstance(appid, int):
            raise SteamResponseError("Steam game entry is missing an integer 'appid'")

        playtime = item.get("playtime_forever", 0)
        if not isinstance(playtime, int) or playtime < 0:
            raise SteamResponseError(f"Invalid playtime for appid {appid}")

        games.append(
            OwnedGame(
                appid=appid,
                name=item.get("name") if isinstance(item.get("name"), str) else None,
                playtime_forever=playtime,
                img_icon_url=(
                    item.get("img_icon_url")
                    if isinstance(item.get("img_icon_url"), str)
                    else None
                ),
            )
        )

    count = response.get("game_count")
    return OwnedGamesResult(
        games=games,
        steam_reported_count=count if isinstance(count, int) else None,
    )


def fetch_owned_games(
    steam_id64: str | None = None, timeout: int | None = None
) -> OwnedGamesResult:
    """Fetch and parse the user's owned games from Steam.

    ``steam_id64`` comes from the logged-in session when present; otherwise
    the configured ``STEAM_ID64`` fallback is used. Raises SteamConfigError,
    SteamAuthError, SteamNetworkError or SteamResponseError. Error messages
    never include the API key.
    """
    _ensure_configured(steam_id64)
    effective_timeout = timeout or Config.STEAM_HTTP_TIMEOUT

    try:
        response = requests.get(
            STEAM_OWNED_GAMES_URL,
            params=build_params(steam_id64),
            timeout=effective_timeout,
        )
    except requests.Timeout as exc:
        raise SteamNetworkError("Steam request timed out") from exc
    except requests.RequestException as exc:
        # Only the exception class is surfaced; the URL (which carries the
        # key as a query parameter) is intentionally not included.
        raise SteamNetworkError(f"Steam request failed ({type(exc).__name__})") from exc

    if response.status_code == PRIVATE_PROFILE_STATUS:
        raise SteamAuthError(
            "Steam denied access; check the API key and the profile's game-details privacy"
        )
    if response.status_code == 401:
        raise SteamAPIKeyRejectedError("Steam rejected the API key")
    if response.status_code >= 400:
        raise SteamAPIError(f"Steam returned HTTP {response.status_code}")

    try:
        payload = response.json()
    except ValueError as exc:
        raise SteamResponseError("Steam returned a non-JSON body") from exc

    return parse_owned_games(payload)


def parse_player_summary(payload: Any, expected_id: str) -> PlayerSummary:
    """Pick the expected player from a GetPlayerSummaries payload.

    An empty ``players`` list is reported as an error rather than a blank
    profile, so the caller can show a friendly message and keep the session.
    """
    if not isinstance(payload, dict):
        raise SteamResponseError("Steam response is not a JSON object")
    response = payload.get("response")
    if not isinstance(response, dict):
        raise SteamResponseError("Steam response is missing the 'response' object")
    players = response.get("players")
    if not isinstance(players, list):
        raise SteamResponseError("Steam 'players' field is not a list")
    if not players:
        raise SteamResponseError("Steam returned no player summary")

    chosen = None
    for player in players:
        if isinstance(player, dict) and str(player.get("steamid")) == expected_id:
            chosen = player
            break
    if chosen is None:
        raise SteamResponseError("Steam summary does not match the logged-in account")

    avatar = chosen.get("avatarfull") or chosen.get("avatarmedium") or chosen.get("avatar")
    visibility = chosen.get("communityvisibilitystate")
    return PlayerSummary(
        steam_id64=expected_id,
        persona_name=(
            chosen.get("personaname") if isinstance(chosen.get("personaname"), str) else None
        ),
        avatar_url=avatar if isinstance(avatar, str) and avatar else None,
        profile_url=(
            chosen.get("profileurl")
            if isinstance(chosen.get("profileurl"), str)
            else None
        ),
        community_visibility_state=visibility if isinstance(visibility, int) else None,
    )


def fetch_player_summary(
    steam_id64: str, timeout: int | None = None
) -> PlayerSummary:
    """Fetch the public profile (name, avatar, URL) for a Steam account."""
    key = (Config.STEAM_API_KEY or "").strip()
    if not key or key == "REPLACE_ME":
        raise SteamConfigError("Steam API key is not configured")
    if not steam_id64 or not steam_id64.strip():
        raise SteamConfigError("SteamID64 is not configured")

    effective_timeout = timeout or Config.STEAM_HTTP_TIMEOUT
    try:
        response = requests.get(
            STEAM_PLAYER_SUMMARIES_URL,
            params={"key": Config.STEAM_API_KEY, "steamids": steam_id64, "format": "json"},
            timeout=effective_timeout,
        )
    except requests.Timeout as exc:
        raise SteamNetworkError("Steam request timed out") from exc
    except requests.RequestException as exc:
        raise SteamNetworkError(f"Steam request failed ({type(exc).__name__})") from exc

    if response.status_code in (401, PRIVATE_PROFILE_STATUS):
        raise SteamAuthError("Steam rejected the API key")
    if response.status_code >= 400:
        raise SteamAPIError(f"Steam returned HTTP {response.status_code}")

    try:
        payload = response.json()
    except ValueError as exc:
        raise SteamResponseError("Steam returned a non-JSON body") from exc
    return parse_player_summary(payload, steam_id64)


def _as_genre_id(value: Any) -> int | None:
    """Steam store sends genre ids as either ints or digit strings."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def _store_description_by_genre_id(descriptions: Any) -> dict[int, str]:
    """Map a store ``genres`` list to {genre_id: description}."""
    if not isinstance(descriptions, list):
        return {}
    mapping: dict[int, str] = {}
    for entry in descriptions:
        if not isinstance(entry, dict):
            continue
        genre_id = _as_genre_id(entry.get("id"))
        description = entry.get("description")
        if genre_id is not None and isinstance(description, str) and description.strip():
            mapping.setdefault(genre_id, description.strip())
    return mapping


def _genre_names(
    local_descriptions: Any,
    english_descriptions: list,
) -> list[StoreGenre]:
    """Build genre rows using real store labels for any missing translation."""
    local_by_id = _store_description_by_genre_id(local_descriptions)
    english_by_id = _store_description_by_genre_id(english_descriptions)
    genres: list[StoreGenre] = []
    for genre_id in _genre_ids_from_list(local_descriptions):
        if genre_id in STEAM_GENRES:
            name_zh, name_en = STEAM_GENRES[genre_id]
        else:
            local = local_by_id.get(genre_id, "")
            english = english_by_id.get(genre_id, "")
            if not (local or english):
                continue
            name_zh = local or english
            name_en = english or local
        genres.append(
            StoreGenre(
                steam_genre_id=str(genre_id),
                name_zh=name_zh[:64],
                name_en=name_en[:64],
            )
        )
    return genres


# 提取商店元数据和题材，不把商店标价作为个人历史支出。
def parse_app_details(
    appid: int,
    payload: Any,
    english_payload: Any = None,
) -> AppDetails:
    """Parse one appdetails response.

    ``success: false`` means the store has no page for this app (delisted,
    region-locked); it is returned as ``available=False`` rather than an
    error so the caller can skip it without aborting the batch.

    Unmapped genres use the available store description in both display
    fields when only one language is available.
    """
    if not isinstance(payload, dict):
        raise SteamResponseError("appdetails response is not a JSON object")
    entry = payload.get(str(appid))
    if not isinstance(entry, dict):
        raise SteamResponseError("appdetails response is missing the requested appid")
    if not entry.get("success"):
        return AppDetails(
            appid=appid, developer=None, is_free_to_play=None, genres=[], available=False
        )

    data = entry.get("data")
    if not isinstance(data, dict):
        raise SteamResponseError("appdetails 'data' field is missing")

    developers = data.get("developers")
    developer = None
    if isinstance(developers, list) and developers:
        names = [d.strip() for d in developers if isinstance(d, str) and d.strip()]
        if names:
            developer = ", ".join(names)[:255]

    # An absent or malformed store flag stays unknown; it is not evidence
    # that the game is paid or that the user's acquisition was free.
    is_free = data.get("is_free")
    is_free_to_play = is_free if isinstance(is_free, bool) else None

    english_genres = []
    if isinstance(english_payload, dict):
        english_entry = english_payload.get(str(appid))
        if (
            isinstance(english_entry, dict)
            and english_entry.get("success")
            and isinstance(english_entry.get("data"), dict)
        ):
            raw = english_entry["data"].get("genres")
            if isinstance(raw, list):
                english_genres = raw

    return AppDetails(
        appid=appid,
        developer=developer,
        is_free_to_play=is_free_to_play,
        genres=_genre_names(data.get("genres"), english_genres),
        available=True,
    )


def _genre_ids_from_list(raw: Any) -> list[int]:
    """Extract valid integer genre ids from a store ``genres`` list."""
    if not isinstance(raw, list):
        return []
    ids: list[int] = []
    for item in raw:
        if isinstance(item, dict):
            genre_id = _as_genre_id(item.get("id"))
            if genre_id is not None:
                ids.append(genre_id)
    return ids


def _raw_genre_ids(appid: int, payload: Any) -> list[int]:
    """All genre ids present in a raw appdetails payload (any language)."""
    entry = payload.get(str(appid)) if isinstance(payload, dict) else None
    if not isinstance(entry, dict) or not isinstance(entry.get("data"), dict):
        return []
    return _genre_ids_from_list(entry["data"].get("genres"))


def fetch_app_details(
    appid: int,
    timeout: int | None = None,
    language: str = "schinese",
) -> AppDetails:
    """Fetch store details for one app, mapping HTTP 429 to a typed error.

    One ``schinese`` request yields developer, free flag and the genre ids.
    A second ``english`` request is made only when a genre id is outside the
    bundled dictionary, so unknown ids can still be given a bilingual name.
    If English labels are unavailable, retain the real labels from the
    first response. HTTP 429 still stops the batch.
    """
    effective_timeout = timeout or Config.STEAM_HTTP_TIMEOUT
    payload = _fetch_app_details_json(appid, language, effective_timeout)

    details = parse_app_details(appid, payload)
    if not details.available or all(
        genre_id in STEAM_GENRES for genre_id in _raw_genre_ids(appid, payload)
    ):
        return details

    try:
        english_payload = _fetch_app_details_json(appid, "english", effective_timeout)
    except SteamRateLimitError:
        # Unlike a missing translation, rate limiting must stop the caller's
        # batch so it does not immediately send more requests.
        raise
    except SteamAPIError:
        return details
    return parse_app_details(appid, payload, english_payload)


def _fetch_app_details_json(appid: int, language: str, timeout: int) -> Any:
    try:
        response = requests.get(
            STEAM_APP_DETAILS_URL,
            params={
                "appids": str(appid),
                "l": language,
                "filters": "genres,developers,basic",
            },
            timeout=timeout,
        )
    except requests.Timeout as exc:
        raise SteamNetworkError("Store request timed out") from exc
    except requests.RequestException as exc:
        raise SteamNetworkError(f"Store request failed ({type(exc).__name__})") from exc

    if response.status_code == 429:
        raise SteamRateLimitError("Store appdetails rate limit reached")
    if response.status_code >= 400:
        raise SteamAPIError(f"Store returned HTTP {response.status_code}")

    try:
        return response.json()
    except ValueError as exc:
        raise SteamResponseError("Store returned a non-JSON body") from exc


# 区分尚未同步与无成就；后者使用零解锁、零总数。
def parse_player_achievements(appid: int, payload: Any) -> PlayerAchievements:
    """Parse a GetPlayerAchievements JSON payload into unlocked/total counts.

    Steam reports apps without achievements as ``success: false`` with
    ``error: "Requested app has no stats"``, or as ``success: true`` with no
    ``achievements`` list. Those become ``has_achievements=False`` (0 / 0).
    """
    if not isinstance(payload, dict):
        raise SteamResponseError("Steam achievements response is not a JSON object")
    playerstats = payload.get("playerstats")
    if not isinstance(playerstats, dict):
        raise SteamResponseError("Steam achievements response is missing 'playerstats'")

    if not playerstats.get("success"):
        error_text = str(playerstats.get("error") or "").strip()
        lowered = error_text.lower()
        if "profile is not public" in lowered or "private" in lowered:
            raise SteamAuthError(
                "Steam denied access; check the profile's game-details privacy"
            )
        if "no stats" in lowered:
            return PlayerAchievements(
                appid=appid, unlocked=0, total=0, has_achievements=False
            )
        raise SteamResponseError(
            f"Steam achievements request failed for app {appid}: {error_text or 'unknown error'}"
        )

    # A successful response without a list represents no achievements;
    # a failed response is classified above before reaching this fallback.
    raw_achievements = playerstats.get("achievements")
    if raw_achievements is None:
        return PlayerAchievements(
            appid=appid, unlocked=0, total=0, has_achievements=False
        )
    if not isinstance(raw_achievements, list):
        raise SteamResponseError("Steam 'achievements' field is not a list")

    unlocked = 0
    for entry in raw_achievements:
        if not isinstance(entry, dict):
            raise SteamResponseError("Steam achievement entry is not an object")
        achieved = entry.get("achieved", 0)
        if isinstance(achieved, bool):
            unlocked += int(achieved)
        elif isinstance(achieved, int) and achieved in (0, 1):
            unlocked += achieved
        else:
            raise SteamResponseError("Steam achievement 'achieved' field must be 0 or 1")

    total = len(raw_achievements)
    return PlayerAchievements(
        appid=appid,
        unlocked=unlocked,
        total=total,
        has_achievements=total > 0,
    )


def fetch_player_achievements(
    appid: int,
    steam_id64: str | None = None,
    timeout: int | None = None,
) -> PlayerAchievements:
    """Fetch player achievement counts for a single Steam appid."""
    _ensure_configured(steam_id64)
    effective_timeout = timeout or Config.STEAM_HTTP_TIMEOUT

    try:
        response = requests.get(
            STEAM_PLAYER_ACHIEVEMENTS_URL,
            params={
                "key": Config.STEAM_API_KEY,
                "steamid": _resolved_steam_id(steam_id64),
                "appid": str(appid),
                "format": "json",
            },
            timeout=effective_timeout,
        )
    except requests.Timeout as exc:
        raise SteamNetworkError("Steam request timed out") from exc
    except requests.RequestException as exc:
        raise SteamNetworkError(f"Steam request failed ({type(exc).__name__})") from exc

    if response.status_code == 401:
        raise SteamAPIKeyRejectedError("Steam rejected the API key")
    if response.status_code == PRIVATE_PROFILE_STATUS:
        raise SteamAuthError(
            "Steam denied access; check the API key and the profile's game-details privacy"
        )
    if response.status_code == 429:
        raise SteamRateLimitError("Steam achievements rate limit reached")

    body_text = getattr(response, "text", "") or ""
    if "profile is not public" in body_text.lower():
        raise SteamAuthError(
            "Steam denied access; check the profile's game-details privacy"
        )

    # Steam answers HTTP 400 with JSON playerstats when an app has no stats.
    if response.status_code == 400:
        try:
            payload = response.json()
        except ValueError as exc:
            raise SteamAPIError("Steam returned HTTP 400") from exc
        if isinstance(payload, dict) and isinstance(payload.get("playerstats"), dict):
            return parse_player_achievements(appid, payload)
        raise SteamAPIError("Steam returned HTTP 400")

    if response.status_code >= 400:
        raise SteamAPIError(f"Steam returned HTTP {response.status_code}")

    try:
        payload = response.json()
    except ValueError as exc:
        raise SteamResponseError("Steam returned a non-JSON body") from exc
    return parse_player_achievements(appid, payload)

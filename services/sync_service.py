# 协调游戏库同步、商店元数据与成就进度的分批更新。
"""Steam library synchronisation into openGauss.

Design constraints from PLAN.md that this module enforces:

* Game and library-entry writes happen in a single transaction: either
  every game of a sync is written or none of them.
* A failed or empty upstream result must never delete local rows.
* Only Steam-owned fields are updated on existing rows; user-maintained
  fields (acquisition type, purchases) and separately synced achievement
  counts are preserved by library sync.
* Every attempt is recorded in sync_logs, including failures, with no key
  or password in the message.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, timedelta, timezone
from typing import Any

import psycopg2

from database.db import DatabaseConfigError, get_connection
from services import steam_api
from services.steam_api import OwnedGame

logger = logging.getLogger(__name__)

# openGauss 的 A 兼容模式使用 ON DUPLICATE KEY UPDATE 完成更新或插入。
# 冲突由唯一的 steam_appid 判断，因此已有游戏的 game_id 保持不变。
UPSERT_GAME_SQL = """
INSERT INTO steam.games (steam_appid, game_name, image_url, source)
VALUES (%s, %s, %s, 'steam')
ON DUPLICATE KEY UPDATE
    game_name = EXCLUDED.game_name,
    image_url = COALESCE(EXCLUDED.image_url, steam.games.image_url),
    updated_at = now()
RETURNING game_id
"""

UPSERT_ENTRY_SQL = """
INSERT INTO steam.library_entries (game_id, play_minutes, last_synced_at)
VALUES (%s, %s, now())
ON DUPLICATE KEY UPDATE
    play_minutes = EXCLUDED.play_minutes,
    last_synced_at = now(),
    updated_at = now()
"""


@dataclass
class SyncResult:
    """Outcome of a sync attempt."""

    status: str  # 'success' | 'failed'
    fetched_count: int = 0
    created_count: int = 0
    updated_count: int = 0
    message: str | None = None
    sync_id: int | None = None
    # 向调用方提供稳定的失败分类：privacy、config 或 other。
    error_code: str | None = None


@dataclass
class EnrichResult:
    """Outcome of one appdetails enrichment batch."""

    processed: int = 0
    enriched: int = 0
    failed: int = 0
    remaining: int = 0
    rate_limited: bool = False
    # 数据库不可达导致批次提前停止时置位；remaining 为 -1，客户端不得继续。
    db_error: bool = False
    skipped_appids: list[int] | None = None


@dataclass
class AchievementSyncResult:
    """Outcome of one Steam achievement-sync batch."""

    processed: int = 0
    updated: int = 0
    no_achievements: int = 0
    failed: int = 0
    remaining: int = 0
    rate_limited: bool = False
    db_error: bool = False
    error_code: str | None = None
    message: str | None = None
    done_appids: list[int] | None = None
    failed_appids: list[int] | None = None


def _icon_url(game: OwnedGame) -> str | None:
    if not game.img_icon_url:
        return None
    return (
        "https://media.steampowered.com/steamcommunity/public/images/apps/"
        f"{game.appid}/{game.img_icon_url}.jpg"
    )


def _record_running_log() -> int:
    """Commit a 'running' log row before touching game data."""
    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO steam.sync_logs (status) VALUES ('running') RETURNING sync_id"
            )
            return cur.fetchone()[0]
    finally:
        conn.close()


def _finish_log(sync_id: int, status: str, fetched_count: int, message: str | None) -> None:
    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE steam.sync_logs "
                "SET status = %s, fetched_count = %s, message = %s, "
                "sync_finished_at = now() WHERE sync_id = %s",
                (status, fetched_count, message, sync_id),
            )
    finally:
        conn.close()


def _safe_finish_log(
    sync_id: int, status: str, fetched_count: int, message: str | None
) -> None:
    """Best-effort log update: never let a vanished database mask the result."""
    try:
        _finish_log(sync_id, status, fetched_count, message)
    except (psycopg2.Error, DatabaseConfigError) as exc:
        logger.error("steam sync: could not finalise log: %s", type(exc).__name__)


# 按 Steam AppID 幂等写入，避免重复同步生成重复游戏。
def upsert_games(cur, games: Iterable[OwnedGame]) -> tuple[int, int]:
    """Write games + library entries on an existing cursor.

    Returns (created, updated) counts, where ``created`` counts games that
    did not exist before this sync.
    """
    created = 0
    updated = 0
    for game in games:
        cur.execute(
            "SELECT game_id FROM steam.games WHERE steam_appid = %s",
            (game.appid,),
        )
        if cur.fetchone() is None:
            created += 1
        else:
            updated += 1

        cur.execute(UPSERT_GAME_SQL, (game.appid, game.name, _icon_url(game)))
        game_id = cur.fetchone()[0]
        cur.execute(UPSERT_ENTRY_SQL, (game_id, game.play_minutes))
    return created, updated


def _classify_sync_error(exc: steam_api.SteamAPIError) -> str:
    """Map an adapter exception to a stable code the UI can translate.

    The mapping uses exception types rather than message text so a wording
    change in the adapter cannot silently break the user-facing notice.
    """
    if isinstance(exc, steam_api.SteamConfigError):
        return "config"
    if isinstance(exc, steam_api.SteamAPIKeyRejectedError):
        return "api_key_rejected"
    if isinstance(exc, steam_api.SteamAuthError):
        return "privacy"
    return "other"


# 先获取并验证远端数据，再写入数据库；失败不会清空本地库。
def sync_steam_library(steam_id64: str | None = None) -> SyncResult:
    """Fetch owned games from Steam and persist them.

    ``steam_id64`` comes from the logged-in session when present; otherwise
    the configured fallback is used. The running log row is committed first
    so a crash mid-sync still leaves a trace. Game writes then run in their
    own transaction; on any failure that transaction is rolled back and the
    log is marked failed in a separate commit, so partial data never
    survives.
    """
    try:
        sync_id = _record_running_log()
    except (psycopg2.Error, DatabaseConfigError) as exc:
        # 数据库不可达或未配置时返回失败结果，让调用方显示提示而非 500 页面。
        message = f"database unavailable ({type(exc).__name__})"
        logger.error("steam sync: could not open sync log: %s", message)
        return SyncResult(status="failed", message=message, error_code="other")

    try:
        fetched = steam_api.fetch_owned_games(steam_id64=steam_id64)
    except steam_api.SteamAPIError as exc:
        _safe_finish_log(sync_id, "failed", 0, exc.message)
        logger.warning("steam sync failed: %s", exc.message)
        return SyncResult(
            status="failed",
            message=exc.message,
            sync_id=sync_id,
            error_code=_classify_sync_error(exc),
        )

    conn = None
    try:
        conn = get_connection()
        with conn, conn.cursor() as cur:
            # Steam 响应为空时不写入数据，也不能据此删除本地游戏。
            created, updated = upsert_games(cur, fetched.games)
    except psycopg2.Error as exc:
        message = f"database write failed ({type(exc).__name__})"
        _safe_finish_log(sync_id, "failed", 0, message)
        logger.error("steam sync db failure: %s", message)
        return SyncResult(status="failed", message=message, sync_id=sync_id, error_code="other")
    finally:
        if conn is not None:
            conn.close()

    _safe_finish_log(sync_id, "success", len(fetched.games), None)
    return SyncResult(
        status="success",
        fetched_count=len(fetched.games),
        created_count=created,
        updated_count=updated,
        sync_id=sync_id,
    )


def _iso(value: Any, default_tz: timezone | None = None) -> str | None:
    """Serialise a timestamp as ISO 8601 so the browser can parse it.

    Flask would otherwise encode a datetime with RFC 2822 via http_date,
    which ``new Date(...)`` cannot localise reliably. When a naive datetime
    comes from a TIMESTAMP WITHOUT TIME ZONE column, attach ``default_tz``
    so the browser converts it to the user's local timezone accurately.
    """
    if value is None:
        return None
    if getattr(value, "tzinfo", None) is None and default_tz is not None:
        value = value.replace(tzinfo=default_tz)
    return value.isoformat()


def latest_sync_logs(limit: int = 10) -> list[dict[str, Any]]:
    """Return recent sync log rows (newest first) for display."""
    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "SELECT sync_id, sync_started_at, sync_finished_at, status, "
                "fetched_count, message, extract(timezone FROM now())::int "
                "FROM steam.sync_logs "
                "ORDER BY sync_id DESC LIMIT %s",
                (limit,),
            )
            rows = cur.fetchall()
    finally:
        conn.close()

    items: list[dict[str, Any]] = []
    for r in rows:
        offset_seconds = int(r[6] or 0)
        db_tz = (
            UTC
            if offset_seconds == 0
            else timezone(timedelta(seconds=offset_seconds))
        )
        items.append(
            {
                "sync_id": r[0],
                "sync_started_at": _iso(r[1], db_tz),
                "sync_finished_at": _iso(r[2], db_tz),
                "status": r[3],
                "fetched_count": r[4],
                "message": r[5],
            }
        )
    return items


# --- store metadata enrichment (v1.2) -------------------------------------

# 商店 appdetails 接口按 IP 限流（约每 5 分钟 200 次），请求之间须留出间隔。
APP_DETAILS_PAUSE_SECONDS = 0.5

# 候选游戏来自 Steam、有 AppID、尚无题材且未隐藏。
# 跳过列表按调用生成 IN 占位符；列表为空时仍使用普通兼容查询。
_ENRICH_CANDIDATE_WHERE = """
FROM steam.games g
JOIN steam.library_entries e ON e.game_id = g.game_id
WHERE g.source = 'steam'
  AND g.steam_appid IS NOT NULL
  AND COALESCE(e.is_hidden, FALSE) = FALSE
  AND NOT EXISTS (
      SELECT 1 FROM steam.game_genres gg WHERE gg.game_id = g.game_id
  )
"""


def _skip_clause(skip_appids: set[int]) -> tuple[str, list[int]]:
    if not skip_appids:
        return "", []
    # 只拼接占位符数量，AppID 始终使用绑定参数，即使跳过列表很大也如此。
    placeholders = ", ".join(["%s"] * len(skip_appids))
    return f"  AND g.steam_appid NOT IN ({placeholders})\n", list(skip_appids)


def _build_candidate_sql(
    where_clause: str, order_clause: str, skip_appids: set[int]
) -> tuple[str, list[int]]:
    skip_sql, params = _skip_clause(skip_appids)
    sql = (
        "SELECT g.game_id, g.steam_appid"
        + where_clause
        + skip_sql
        + order_clause
        + " LIMIT %s"
    )
    return sql, params


def _build_remaining_sql(where_clause: str, skip_appids: set[int]) -> tuple[str, list[int]]:
    skip_sql, params = _skip_clause(skip_appids)
    return "SELECT count(*)" + where_clause + skip_sql, params


def _candidate_sql(skip_appids: set[int]) -> tuple[str, list[int]]:
    return _build_candidate_sql(_ENRICH_CANDIDATE_WHERE, "ORDER BY g.game_id", skip_appids)


def _remaining_sql(skip_appids: set[int]) -> tuple[str, list[int]]:
    return _build_remaining_sql(_ENRICH_CANDIDATE_WHERE, skip_appids)

# openGauss 使用 ON DUPLICATE KEY UPDATE 按唯一的 steam_genre_id 处理冲突，
# 并返回已有 genre_id。
UPSERT_GENRE_SQL = """
INSERT INTO steam.genres (steam_genre_id, name_zh, name_en)
VALUES (%s, %s, %s)
ON DUPLICATE KEY UPDATE
    name_zh = CASE WHEN steam.genres.name_zh = '' THEN EXCLUDED.name_zh
                   ELSE steam.genres.name_zh END,
    name_en = CASE WHEN steam.genres.name_en = '' THEN EXCLUDED.name_en
                   ELSE steam.genres.name_en END
RETURNING genre_id
"""

# 仅补全用户尚未设置的开发商，并刷新由商店维护的免费标记。
UPDATE_GAME_METADATA_SQL = """
UPDATE steam.games
SET developer = CASE WHEN developer IS NULL OR developer = '' THEN %s
                     ELSE developer END,
    is_free_to_play = COALESCE(%s, is_free_to_play),
    updated_at = now()
WHERE game_id = %s
"""

LINK_GENRE_SQL = """
INSERT INTO steam.game_genres (game_id, genre_id)
SELECT %s, %s
WHERE NOT EXISTS (
    SELECT 1 FROM steam.game_genres WHERE game_id = %s AND genre_id = %s
)
"""


def _load_candidates(sql: str, params: list[int], limit: int) -> list[tuple[int, int]]:
    limit = max(1, min(limit, 50))
    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(sql, [*params, limit])
            return [(row[0], row[1]) for row in cur.fetchall()]
    finally:
        conn.close()


def _count_matching(sql: str, params: list[int]) -> int:
    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(sql, params)
            return int(cur.fetchone()[0])
    finally:
        conn.close()


def _enrich_candidates(limit: int, skip_appids: set[int]) -> list[tuple[int, int]]:
    sql, params = _candidate_sql(skip_appids)
    return _load_candidates(sql, params, limit)


def _count_remaining(skip_appids: set[int]) -> int:
    sql, params = _remaining_sql(skip_appids)
    return _count_matching(sql, params)


def _pause(seconds: float) -> None:
    """Throttle store requests; a zero value (used by tests) is a no-op."""
    if seconds:
        time.sleep(seconds)


def _apply_app_details(game_id: int, details: steam_api.AppDetails) -> int:
    """Write one game's store metadata in its own transaction.

    Returns the number of genre links written, so the caller can skip games
    that yield no usable genre. Both display fields must be populated, which
    may include the same Steam label when only one language is available.
    """
    genre_rows = [
        genre
        for genre in details.genres
        if genre.name_zh and genre.name_en
    ]
    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                UPDATE_GAME_METADATA_SQL,
                (details.developer, details.is_free_to_play, game_id),
            )
            for genre in genre_rows:
                cur.execute(
                    UPSERT_GENRE_SQL,
                    (genre.steam_genre_id, genre.name_zh, genre.name_en),
                )
                genre_id = cur.fetchone()[0]
                cur.execute(LINK_GENRE_SQL, (game_id, genre_id, game_id, genre_id))
    finally:
        conn.close()
    return len(genre_rows)


# 按批获取公开商店数据，遇到限流时保留已完成的进度。
def enrich_steam_metadata(
    limit: int = 10,
    skip_appids: set[int] | None = None,
    *,
    pause_seconds: float | None = None,
) -> EnrichResult:
    """Fetch store details for a batch of un-enriched Steam games.

    Each game is committed in its own transaction, so a mid-batch failure or
    a 429 keeps everything already written. On 429 the batch stops at once
    and ``rate_limited`` is set; delisted/region-locked apps are reported in
    ``skipped_appids`` so the caller can avoid them for this session.

    ``pause_seconds`` throttles one request per game to respect the store's
    IP rate limit; tests pass ``0`` to run instantly.
    """
    if pause_seconds is None:
        pause_seconds = APP_DETAILS_PAUSE_SECONDS
    skipped_input = skip_appids or set()
    limit = max(1, min(limit, 50))
    try:
        candidates = _enrich_candidates(limit, skipped_input)
    except psycopg2.Error as exc:
        logger.error("enrich: could not load candidates: %s", type(exc).__name__)
        return EnrichResult(remaining=-1, db_error=True, skipped_appids=[])

    result = EnrichResult(skipped_appids=[])
    for game_id, appid in candidates:
        try:
            details = steam_api.fetch_app_details(appid)
        except steam_api.SteamRateLimitError:
            result.rate_limited = True
            break
        except steam_api.SteamAPIError as exc:
            logger.warning("appdetails failed for %s: %s", appid, type(exc).__name__)
            result.processed += 1
            result.failed += 1
            result.skipped_appids.append(appid)
            _pause(pause_seconds)
            continue

        # 以下分支都对应一次真实请求；无论处理结果如何均计数并限速一次。
        result.processed += 1

        if not details.available:
            result.skipped_appids.append(appid)
            _pause(pause_seconds)
            continue

        try:
            written = _apply_app_details(game_id, details)
        except psycopg2.Error as exc:
            logger.error("appdetails write failed for %s: %s", appid, type(exc).__name__)
            result.failed += 1
            result.skipped_appids.append(appid)
            result.db_error = True
            # 数据库可能不可达；停止处理，避免剩余候选继续消耗商店请求额度。
            break

        # 没有可用题材的游戏仍符合候选条件；本轮将其标记为跳过，避免反复请求。
        if written == 0:
            result.skipped_appids.append(appid)
            _pause(pause_seconds)
            continue

        result.enriched += 1
        _pause(pause_seconds)

    if result.db_error:
        result.remaining = -1
    else:
        try:
            result.remaining = _count_remaining(skipped_input | set(result.skipped_appids))
        except psycopg2.Error as exc:
            # 批次结束后数据库不可达时报告应停止的状态，不返回虚假的剩余数量。
            logger.error("enrich: could not count remaining: %s", type(exc).__name__)
            result.remaining = -1
            result.db_error = True
    return result


# --- Steam achievement sync (v1.3) ----------------------------------------

# 候选为已游玩、可见且尚未确认无成就的 Steam 游戏；跳过未启动及手动游戏。
_ACHIEVEMENT_CANDIDATE_WHERE = """
FROM steam.games g
JOIN steam.library_entries e ON e.game_id = g.game_id
WHERE g.source = 'steam'
  AND g.steam_appid IS NOT NULL
  AND COALESCE(e.is_hidden, FALSE) = FALSE
  AND COALESCE(e.play_minutes, 0) > 0
  AND COALESCE(e.achievements_total, -1) <> 0
"""

UPDATE_ACHIEVEMENTS_SQL = """
UPDATE steam.library_entries
SET achievements_unlocked = %s,
    achievements_total = %s,
    achievements_synced_at = now(),
    updated_at = now()
WHERE game_id = %s
"""


def _achievement_candidate_sql(skip_appids: set[int]) -> tuple[str, list[int]]:
    # 优先同步从未同步的游戏，其次处理最旧结果，使重复批次能更新已有计数。
    return _build_candidate_sql(
        _ACHIEVEMENT_CANDIDATE_WHERE,
        "ORDER BY e.achievements_synced_at ASC NULLS FIRST, g.game_id",
        skip_appids,
    )


def _achievement_remaining_sql(skip_appids: set[int]) -> tuple[str, list[int]]:
    return _build_remaining_sql(_ACHIEVEMENT_CANDIDATE_WHERE, skip_appids)


def _achievement_candidates(limit: int, skip_appids: set[int]) -> list[tuple[int, int]]:
    sql, params = _achievement_candidate_sql(skip_appids)
    return _load_candidates(sql, params, limit)


def _count_achievement_remaining(skip_appids: set[int]) -> int:
    sql, params = _achievement_remaining_sql(skip_appids)
    return _count_matching(sql, params)


def _apply_player_achievements(
    game_id: int, achievements: steam_api.PlayerAchievements
) -> None:
    """Persist unlocked/total counts for one game in its own transaction."""
    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                UPDATE_ACHIEVEMENTS_SQL,
                (achievements.unlocked, achievements.total, game_id),
            )
    finally:
        conn.close()


# 分批同步成就，跳过未游玩游戏并保留已完成的结果。
def sync_steam_achievements(
    steam_id64: str | None = None,
    limit: int = 10,
    skip_appids: set[int] | None = None,
    *,
    pause_seconds: float | None = None,
) -> AchievementSyncResult:
    """Fetch Steam achievements for a batch of played Steam games.

    Skips games with ``play_minutes = 0``, manual games, hidden games, and
    apps already recorded with ``achievements_total = 0``. Each game commits
    in its own transaction; 429 or auth/config errors stop the batch while
    keeping already-written counts.
    """
    if pause_seconds is None:
        pause_seconds = APP_DETAILS_PAUSE_SECONDS
    skipped_input = skip_appids or set()
    limit = max(1, min(limit, 50))
    try:
        candidates = _achievement_candidates(limit, skipped_input)
    except psycopg2.Error as exc:
        logger.error("achievements: could not load candidates: %s", type(exc).__name__)
        return AchievementSyncResult(
            remaining=-1, db_error=True, done_appids=[], failed_appids=[]
        )

    result = AchievementSyncResult(done_appids=[], failed_appids=[])
    for game_id, appid in candidates:
        try:
            achievements = steam_api.fetch_player_achievements(
                appid, steam_id64=steam_id64
            )
        except steam_api.SteamRateLimitError:
            result.rate_limited = True
            result.error_code = "rate_limited"
            break
        except (
            steam_api.SteamConfigError,
            steam_api.SteamAPIKeyRejectedError,
            steam_api.SteamAuthError,
        ) as exc:
            result.error_code = _classify_sync_error(exc)
            result.message = exc.message
            break
        except steam_api.SteamAPIError as exc:
            logger.warning("achievements failed for %s: %s", appid, type(exc).__name__)
            result.processed += 1
            result.failed += 1
            # 本轮将单个游戏的失败视为已处理，避免客户端下一批立即再次选择它。
            result.done_appids.append(appid)
            result.failed_appids.append(appid)
            _pause(pause_seconds)
            continue

        result.processed += 1
        try:
            _apply_player_achievements(game_id, achievements)
        except psycopg2.Error as exc:
            logger.error("achievements write failed for %s: %s", appid, type(exc).__name__)
            result.failed += 1
            result.done_appids.append(appid)
            result.failed_appids.append(appid)
            result.db_error = True
            break

        result.done_appids.append(appid)
        if achievements.has_achievements:
            result.updated += 1
        else:
            result.no_achievements += 1
        _pause(pause_seconds)

    if result.db_error:
        result.remaining = -1
    else:
        try:
            result.remaining = _count_achievement_remaining(
                skipped_input | set(result.done_appids)
            )
        except psycopg2.Error as exc:
            logger.error("achievements: could not count remaining: %s", type(exc).__name__)
            result.remaining = -1
            result.db_error = True
    return result

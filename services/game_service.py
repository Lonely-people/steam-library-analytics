# 管理游戏库记录、筛选和获取方式更新。
"""Game catalogue service: listing, search, filtering and CRUD.

Business rules enforced here (from PLAN.md / CLAUDE.md):

* A Steam-synced game cannot be deleted from the local library; it is
  hidden instead, so the next sync does not bring it back. A manually
  added game can be deleted outright.
* ``games.is_free_to_play`` (store flag) and
  ``library_entries.acquisition_type`` (how the user obtained it) stay
  separate and are never derived from one another.
* Deleting a game with purchase records requires an explicit flag, because
  purchase data is user-entered and not recoverable from Steam.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from database.db import get_connection

SOURCE_STEAM = "steam"
SOURCE_MANUAL = "manual"

ACQUISITION_TYPES = ("unknown", "paid", "free_to_play", "free_claimed", "gift")

SORT_OPTIONS = {
    "name_asc": "g.game_name ASC, g.game_id ASC",
    "playtime_desc": "COALESCE(e.play_minutes, 0) DESC, g.game_name ASC",
    "playtime_asc": "COALESCE(e.play_minutes, 0) ASC, g.game_name ASC",
    "purchases_desc": "purchase_count DESC, g.game_name ASC",
    "achievements_desc": (
        "(CASE WHEN e.achievements_total > 0 "
        "THEN e.achievements_unlocked * 1.0 / e.achievements_total ELSE -1 END) DESC, "
        "COALESCE(e.achievements_unlocked, -1) DESC, g.game_name ASC"
    ),
}


class GameError(Exception):
    """Base class for game-service errors."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class GameValidationError(GameError):
    """Raised when request data fails validation."""


class GameNotFoundError(GameError):
    """Raised when a game id does not exist."""


class GameConflictError(GameError):
    """Raised when an operation is not allowed, e.g. deleting a Steam game."""


@dataclass(frozen=True)
class GameRecord:
    game_id: int
    steam_appid: int | None
    game_name: str
    developer: str | None
    image_url: str | None
    is_free_to_play: bool | None
    source: str
    play_minutes: int
    acquisition_type: str
    achievements_unlocked: int | None
    achievements_total: int | None
    achievements_synced_at: str | None
    purchase_records_complete: bool
    is_hidden: bool
    purchase_count: int
    genres: tuple[dict[str, Any], ...] = ()


_LIST_SELECT = """
SELECT g.game_id, g.steam_appid, g.game_name, g.developer, g.image_url,
       g.is_free_to_play, g.source,
       COALESCE(e.play_minutes, 0), COALESCE(e.acquisition_type, 'unknown'),
       e.achievements_unlocked, e.achievements_total, e.achievements_synced_at,
       COALESCE(e.purchase_records_complete, FALSE),
       COALESCE(e.is_hidden, FALSE),
       COALESCE((SELECT count(*) FROM steam.purchases p
                 WHERE p.library_id = e.library_id), 0) AS purchase_count
FROM steam.games g
LEFT JOIN steam.library_entries e ON e.game_id = g.game_id
"""

# Genre lookup is a second query rather than a JSON aggregate: openGauss's
# json_agg/json_build_object support is not guaranteed across versions, and
# a failure there would break the whole game list.
_GENRES_FOR_GAMES_SQL = """
SELECT gg.game_id, gr.genre_id, gr.name_zh, gr.name_en, gr.steam_genre_id
FROM steam.game_genres gg
JOIN steam.genres gr ON gr.genre_id = gg.genre_id
WHERE gg.game_id IN ({placeholders})
ORDER BY gr.name_en
"""


def _genres_by_game(game_ids: list[int]) -> dict[int, tuple[dict[str, Any], ...]]:
    if not game_ids:
        return {}
    placeholders = ", ".join(["%s"] * len(game_ids))
    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                _GENRES_FOR_GAMES_SQL.format(placeholders=placeholders), tuple(game_ids)
            )
            rows = cur.fetchall()
    finally:
        conn.close()

    grouped: dict[int, list[dict[str, Any]]] = {}
    for game_id, genre_id, name_zh, name_en, steam_genre_id in rows:
        grouped.setdefault(game_id, []).append(
            {
                "genre_id": genre_id,
                "name_zh": name_zh or "",
                "name_en": name_en or "",
                "steam_genre_id": steam_genre_id or "",
            }
        )
    return {game_id: tuple(items) for game_id, items in grouped.items()}


def _row_to_record(row, genres=()) -> GameRecord:
    return GameRecord(
        game_id=row[0],
        steam_appid=row[1],
        game_name=row[2],
        developer=row[3],
        image_url=row[4],
        is_free_to_play=row[5],
        source=row[6],
        play_minutes=row[7],
        acquisition_type=row[8],
        achievements_unlocked=row[9],
        achievements_total=row[10],
        achievements_synced_at=row[11].isoformat() if row[11] is not None else None,
        purchase_records_complete=row[12],
        is_hidden=row[13],
        purchase_count=row[14],
        genres=genres,
    )


# Store status is only a candidate hint: preserve explicit acquisition
# choices and exclude games with purchase history from the suggested fill.
_STORE_FREE_COND = (
    "g.is_free_to_play = TRUE "
    "AND COALESCE(e.acquisition_type, 'unknown') = 'unknown' "
    "AND NOT EXISTS ("
    "SELECT 1 FROM steam.purchases p WHERE p.library_id = e.library_id"
    ")"
)


# 筛选、排序和分页由数据库执行，再补充游戏题材。
def list_games(
    *,
    search: str | None = None,
    source: str | None = None,
    acquisition_type: str | None = None,
    genre_id: int | None = None,
    free_unknown_only: bool = False,
    include_hidden: bool = False,
    sort: str = "name_asc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[GameRecord], int]:
    """Return (page of games, total matching count).

    Search is a case-insensitive substring match on the game name. Hidden
    games are excluded unless explicitly requested.
    """
    if sort not in SORT_OPTIONS:
        raise GameValidationError("invalid sort option")

    limit = max(1, min(limit, 200))
    offset = max(0, offset)

    conditions: list[str] = []
    params: list[Any] = []

    if not include_hidden:
        conditions.append("COALESCE(e.is_hidden, FALSE) = FALSE")
    if search:
        conditions.append("g.game_name ILIKE %s")
        params.append(f"%{search.strip()}%")
    if source:
        if source not in (SOURCE_STEAM, SOURCE_MANUAL):
            raise GameValidationError("invalid source filter")
        conditions.append("g.source = %s")
        params.append(source)
    if acquisition_type:
        if acquisition_type not in ACQUISITION_TYPES:
            raise GameValidationError("invalid acquisition_type filter")
        conditions.append("e.acquisition_type = %s")
        params.append(acquisition_type)
    if genre_id is not None:
        if genre_id < 0:
            raise GameValidationError("invalid genre_id filter")
        # Zero is the UI's synthetic uncategorised bucket, not a genre row.
        if genre_id == 0:
            conditions.append(
                "NOT EXISTS (SELECT 1 FROM steam.game_genres gg WHERE gg.game_id = g.game_id)"
            )
        else:
            conditions.append(
                "EXISTS (SELECT 1 FROM steam.game_genres gg "
                "WHERE gg.game_id = g.game_id AND gg.genre_id = %s)"
            )
            params.append(genre_id)
    if free_unknown_only:
        conditions.append(_STORE_FREE_COND)

    where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
    # SQL ordering cannot use a value placeholder; interpolate only a clause
    # selected from the validated allowlist above.
    order_by = SORT_OPTIONS[sort]

    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(f"SELECT count(*) FROM ({_LIST_SELECT}{where}) AS filtered", params)
            total = cur.fetchone()[0]
            cur.execute(
                f"{_LIST_SELECT}{where} ORDER BY {order_by} LIMIT %s OFFSET %s",
                [*params, limit, offset],
            )
            rows = cur.fetchall()
    finally:
        conn.close()

    genres = _genres_by_game([r[0] for r in rows])
    return [_row_to_record(r, genres.get(r[0], ())) for r in rows], total


def list_genres() -> list[dict[str, Any]]:
    """Return distinct genres linked to at least one game for filter dropdowns."""
    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "SELECT DISTINCT gr.genre_id, gr.name_zh, gr.name_en "
                "FROM steam.genres gr "
                "JOIN steam.game_genres gg ON gg.genre_id = gr.genre_id "
                "ORDER BY gr.name_en"
            )
            rows = cur.fetchall()
    finally:
        conn.close()
    return [
        {"genre_id": row[0], "name_zh": row[1] or "", "name_en": row[2] or ""}
        for row in rows
    ]


def get_game(game_id: int) -> GameRecord:
    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(f"{_LIST_SELECT} WHERE g.game_id = %s", (game_id,))
            row = cur.fetchone()
    finally:
        conn.close()
    if row is None:
        raise GameNotFoundError("game not found")
    genres = _genres_by_game([game_id])
    return _row_to_record(row, genres.get(game_id, ()))


def _clean_name(name: Any) -> str:
    if not isinstance(name, str) or not name.strip():
        raise GameValidationError("game_name is required")
    name = name.strip()
    if len(name) > 255:
        raise GameValidationError("game_name is too long (max 255)")
    return name


def _clean_optional_str(value: Any, *, max_len: int, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise GameValidationError(f"{field} must be a string")
    value = value.strip()
    if not value:
        return None
    if len(value) > max_len:
        raise GameValidationError(f"{field} is too long (max {max_len})")
    return value


def create_game(data: dict[str, Any]) -> GameRecord:
    """Create a manual game plus its library entry in one transaction."""
    name = _clean_name(data.get("game_name"))
    developer = _clean_optional_str(data.get("developer"), max_len=255, field="developer")
    acquisition = data.get("acquisition_type", "unknown")
    if acquisition not in ACQUISITION_TYPES:
        raise GameValidationError("invalid acquisition_type")

    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO steam.games (game_name, developer, source) "
                "VALUES (%s, %s, 'manual') RETURNING game_id",
                (name, developer),
            )
            game_id = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO steam.library_entries (game_id, acquisition_type) "
                "VALUES (%s, %s)",
                (game_id, acquisition),
            )
    finally:
        conn.close()
    return get_game(game_id)


def update_game(game_id: int, data: dict[str, Any]) -> GameRecord:
    """Update user-maintained fields only.

    Steam-owned columns (steam_appid, source), play_minutes, and synced
    achievement counts are never writable here.
    """
    current = get_game(game_id)

    name = _clean_name(data["game_name"]) if "game_name" in data else current.game_name
    developer = current.developer
    if "developer" in data:
        developer = _clean_optional_str(data["developer"], max_len=255, field="developer")

    acquisition = data.get("acquisition_type", current.acquisition_type)
    if acquisition not in ACQUISITION_TYPES:
        raise GameValidationError("invalid acquisition_type")
    complete_flag = data.get("purchase_records_complete", current.purchase_records_complete)
    if not isinstance(complete_flag, bool):
        raise GameValidationError("purchase_records_complete must be a boolean")
    hidden = data.get("is_hidden", current.is_hidden)
    if not isinstance(hidden, bool):
        raise GameValidationError("is_hidden must be a boolean")

    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE steam.games SET game_name = %s, developer = %s, "
                "updated_at = now() WHERE game_id = %s",
                (name, developer, game_id),
            )
            # Manual games created before their library entry exists are
            # covered by an upsert-like guard.
            cur.execute(
                "UPDATE steam.library_entries SET acquisition_type = %s, "
                "purchase_records_complete = %s, is_hidden = %s, "
                "updated_at = now() WHERE game_id = %s",
                (acquisition, complete_flag, hidden, game_id),
            )
            if cur.rowcount == 0:
                cur.execute(
                    "INSERT INTO steam.library_entries (game_id, acquisition_type, "
                    "purchase_records_complete, is_hidden) VALUES (%s, %s, %s, %s)",
                    (game_id, acquisition, complete_flag, hidden),
                )
    finally:
        conn.close()
    return get_game(game_id)


_MAX_BULK_GAMES = 200


def _clean_game_ids(game_ids: Any) -> list[int]:
    if not isinstance(game_ids, list) or not game_ids:
        raise GameValidationError("game_ids must be a non-empty list")
    cleaned: list[int] = []
    seen: set[int] = set()
    for value in game_ids:
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise GameValidationError("game_ids must contain positive integers")
        if value not in seen:
            seen.add(value)
            cleaned.append(value)
    if len(cleaned) > _MAX_BULK_GAMES:
        raise GameValidationError(f"too many game_ids (max {_MAX_BULK_GAMES})")
    return cleaned


def _apply_entry_updates(
    cur,
    ids: list[int],
    *,
    acquisition_type: str | None,
    purchase_records_complete: bool | None,
) -> None:
    """Ensure library_entries rows exist for ``ids`` and apply column updates."""
    placeholders = ", ".join(["%s"] * len(ids))
    set_clauses: list[str] = []
    set_params: list[Any] = []
    # None means leave a field untouched; False is an explicit update.
    if acquisition_type is not None:
        set_clauses.append("acquisition_type = %s")
        set_params.append(acquisition_type)
    if purchase_records_complete is not None:
        set_clauses.append("purchase_records_complete = %s")
        set_params.append(purchase_records_complete)
    set_clauses.append("updated_at = now()")

    cur.execute(
        f"SELECT game_id FROM steam.library_entries WHERE game_id IN ({placeholders})",
        tuple(ids),
    )
    existing_entries = {row[0] for row in cur.fetchall()}
    for game_id in ids:
        if game_id not in existing_entries:
            cur.execute(
                "INSERT INTO steam.library_entries (game_id) VALUES (%s)",
                (game_id,),
            )

    cur.execute(
        f"UPDATE steam.library_entries SET {', '.join(set_clauses)} "
        f"WHERE game_id IN ({placeholders})",
        (*set_params, *ids),
    )


# 一次事务更新所选游戏的获取方式或记录完整性。
def bulk_update_games(
    game_ids: Any,
    *,
    acquisition_type: Any = None,
    purchase_records_complete: Any = None,
) -> int:
    """Update acquisition_type and/or purchase_records_complete for many games in one transaction."""
    ids = _clean_game_ids(game_ids)
    if acquisition_type is None and purchase_records_complete is None:
        raise GameValidationError("at least one field to update is required")
    if acquisition_type is not None and acquisition_type not in ACQUISITION_TYPES:
        raise GameValidationError("invalid acquisition_type")
    if purchase_records_complete is not None and not isinstance(
        purchase_records_complete, bool
    ):
        raise GameValidationError("purchase_records_complete must be a boolean")

    placeholders = ", ".join(["%s"] * len(ids))
    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                f"SELECT game_id FROM steam.games WHERE game_id IN ({placeholders})",
                tuple(ids),
            )
            found = {row[0] for row in cur.fetchall()}
            # Reject the whole selection if any game is missing, before
            # creating entries or applying updates to the remaining games.
            if len(found) != len(ids):
                raise GameNotFoundError("game not found")
            _apply_entry_updates(
                cur,
                ids,
                acquisition_type=acquisition_type,
                purchase_records_complete=purchase_records_complete,
            )
    finally:
        conn.close()
    return len(ids)


def count_store_free_candidates() -> int:
    """Count visible store-free games still marked unknown with no purchase records."""
    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) "
                "FROM steam.games g "
                "LEFT JOIN steam.library_entries e ON e.game_id = g.game_id "
                f"WHERE COALESCE(e.is_hidden, FALSE) = FALSE AND {_STORE_FREE_COND}"
            )
            return int(cur.fetchone()[0])
    finally:
        conn.close()


# 商店免费标记只用于筛选候选，确认后才更新个人获取方式。
def apply_store_free_candidates(*, mark_records_complete: Any = True) -> int:
    """Set visible store-free unknown games without purchases to free_to_play."""
    if not isinstance(mark_records_complete, bool):
        raise GameValidationError("mark_records_complete must be a boolean")

    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "SELECT g.game_id "
                "FROM steam.games g "
                "LEFT JOIN steam.library_entries e ON e.game_id = g.game_id "
                f"WHERE COALESCE(e.is_hidden, FALSE) = FALSE AND {_STORE_FREE_COND}"
            )
            ids = [row[0] for row in cur.fetchall()]
            if not ids:
                return 0
            _apply_entry_updates(
                cur,
                ids,
                acquisition_type="free_to_play",
                purchase_records_complete=True if mark_records_complete else None,
            )
    finally:
        conn.close()
    return len(ids)


# 区分手动游戏删除与 Steam 同步游戏隐藏，保护已有记录。
def delete_game(game_id: int, *, force: bool = False) -> str:
    """Delete a manual game, or hide a Steam game.

    Returns ``'deleted'`` or ``'hidden'``. Raises GameConflictError when a
    manual game has purchase records and ``force`` is not set.
    """
    current = get_game(game_id)

    if current.source == SOURCE_STEAM:
        conn = get_connection()
        try:
            with conn, conn.cursor() as cur:
                cur.execute(
                    "UPDATE steam.library_entries SET is_hidden = TRUE, "
                    "updated_at = now() WHERE game_id = %s",
                    (game_id,),
                )
                if cur.rowcount == 0:
                    cur.execute(
                        "INSERT INTO steam.library_entries (game_id, is_hidden) "
                        "VALUES (%s, TRUE)",
                        (game_id,),
                    )
        finally:
            conn.close()
        return "hidden"

    if current.purchase_count > 0 and not force:
        raise GameConflictError(
            "game has purchase records; resend with force=true to delete them too"
        )

    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("DELETE FROM steam.games WHERE game_id = %s", (game_id,))
    finally:
        conn.close()
    return "deleted"


def sync_logs(limit: int = 10) -> list[dict[str, Any]]:
    """Small pass-through so routes do not import the sync service directly."""
    from services.sync_service import latest_sync_logs

    return latest_sync_logs(limit=limit)

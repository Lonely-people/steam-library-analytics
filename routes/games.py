# 提供游戏库、同步和批量更新的 HTTP 接口。
"""Game and sync routes.

Routes only read HTTP input, call the service layer and shape the JSON
reply. All database access is parameterised inside the services.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, jsonify, request, session

from services import game_service, steam_api
from services.game_service import GameError

bp = Blueprint("games", __name__, url_prefix="/api")


def _error(message: str, status: int):
    return jsonify({"error": message}), status


def _game_to_dict(game: game_service.GameRecord) -> dict[str, Any]:
    return {
        "game_id": game.game_id,
        "steam_appid": game.steam_appid,
        "game_name": game.game_name,
        "developer": game.developer,
        "image_url": game.image_url,
        "is_free_to_play": game.is_free_to_play,
        "source": game.source,
        "play_minutes": game.play_minutes,
        "acquisition_type": game.acquisition_type,
        "achievements_unlocked": game.achievements_unlocked,
        "achievements_total": game.achievements_total,
        "achievements_synced_at": game.achievements_synced_at,
        "purchase_records_complete": game.purchase_records_complete,
        "is_hidden": game.is_hidden,
        "purchase_count": game.purchase_count,
        "genres": list(game.genres),
    }


def _as_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    return str(value).lower() in ("1", "true", "yes")


def _as_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


# Steam appids fit comfortably in a signed 64-bit column.
_MAX_APPID = 2**63 - 1


def _as_appid(value: Any) -> int | None:
    """Parse a skip-list appid; reject bools, floats, non-positives, overflow."""
    if isinstance(value, (bool, float)):
        return None
    try:
        appid = int(value)
    except (TypeError, ValueError):
        return None
    if 1 <= appid <= _MAX_APPID:
        return appid
    return None


def _optional_genre_id(value: str | None) -> int | None:
    if value is None or not value.strip():
        return None
    try:
        return int(value)
    except ValueError as exc:
        raise game_service.GameValidationError("invalid genre_id filter") from exc


@bp.get("/games")
def list_games():
    try:
        limit = _as_int(request.args.get("limit"), 50)
        offset = _as_int(request.args.get("offset"), 0)
        genre_id = _optional_genre_id(request.args.get("genre_id"))
        sort = (request.args.get("sort") or "name_asc").strip()
        games, total = game_service.list_games(
            search=request.args.get("search"),
            source=request.args.get("source"),
            acquisition_type=request.args.get("acquisition_type"),
            genre_id=genre_id,
            free_unknown_only=_as_bool(request.args.get("free_unknown_only")),
            include_hidden=_as_bool(request.args.get("include_hidden")),
            sort=sort,
            limit=limit,
            offset=offset,
        )
    except game_service.GameValidationError as exc:
        return _error(exc.message, 400)

    return jsonify(
        {
            "items": [_game_to_dict(g) for g in games],
            "total": total,
            "limit": max(1, min(limit, 200)),
            "offset": max(0, offset),
        }
    )


@bp.get("/genres")
def list_genres():
    return jsonify({"items": game_service.list_genres()})


@bp.post("/games")
def create_game():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("request body must be a JSON object", 400)
    try:
        game = game_service.create_game(data)
    except game_service.GameValidationError as exc:
        return _error(exc.message, 400)
    return jsonify(_game_to_dict(game)), 201


@bp.get("/games/<int:game_id>")
def get_game(game_id: int):
    try:
        game = game_service.get_game(game_id)
    except game_service.GameNotFoundError as exc:
        return _error(exc.message, 404)
    return jsonify(_game_to_dict(game))


@bp.put("/games/<int:game_id>")
def update_game(game_id: int):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("request body must be a JSON object", 400)
    try:
        game = game_service.update_game(game_id, data)
    except game_service.GameNotFoundError as exc:
        return _error(exc.message, 404)
    except game_service.GameValidationError as exc:
        return _error(exc.message, 400)
    return jsonify(_game_to_dict(game))


@bp.post("/games/bulk")
def bulk_update_games():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("request body must be a JSON object", 400)
    try:
        updated = game_service.bulk_update_games(
            data.get("game_ids"),
            acquisition_type=data.get("acquisition_type"),
            purchase_records_complete=data.get("purchase_records_complete"),
        )
    except game_service.GameNotFoundError as exc:
        return _error(exc.message, 404)
    except game_service.GameValidationError as exc:
        return _error(exc.message, 400)
    return jsonify({"updated_count": updated})


@bp.get("/games/free-candidates")
def free_candidates():
    return jsonify({"count": game_service.count_store_free_candidates()})


@bp.post("/games/apply-store-free")
def apply_store_free():
    data = request.get_json(silent=True)
    if data is None:
        data = {}
    if not isinstance(data, dict):
        return _error("request body must be a JSON object", 400)
    mark_complete = data.get("mark_records_complete", True)
    try:
        updated = game_service.apply_store_free_candidates(
            mark_records_complete=mark_complete
        )
    except game_service.GameValidationError as exc:
        return _error(exc.message, 400)
    return jsonify({"updated_count": updated})


@bp.delete("/games/<int:game_id>")
def delete_game(game_id: int):
    try:
        outcome = game_service.delete_game(
            game_id, force=_as_bool(request.args.get("force"))
        )
    except game_service.GameNotFoundError as exc:
        return _error(exc.message, 404)
    except game_service.GameConflictError as exc:
        return _error(exc.message, 409)
    return jsonify({"outcome": outcome, "game_id": game_id})


@bp.get("/steam/sync-logs")
def sync_logs():
    limit = _as_int(request.args.get("limit"), 10)
    return jsonify({"items": game_service.sync_logs(limit=max(1, min(limit, 100)))})


def _session_steam_id() -> str | None:
    """SteamID64 from the logged-in session."""
    user = session.get("steam_user") or {}
    return (user.get("steam_id64") or "").strip() or None


@bp.post("/steam/sync")
def trigger_sync():
    from services import sync_service

    # 已登录身份优先于配置中的备用 Steam ID。
    steam_id64 = _session_steam_id() or steam_api.configured_steam_id()
    if not steam_id64:
        return _error("Steam login or STEAM_ID64 is required", 400)

    result = sync_service.sync_steam_library(steam_id64=steam_id64)
    payload = {
        "status": result.status,
        "fetched_count": result.fetched_count,
        "created_count": result.created_count,
        "updated_count": result.updated_count,
        "message": result.message,
        "sync_id": result.sync_id,
        "error_code": result.error_code,
    }
    return jsonify(payload), (200 if result.status == "success" else 502)


# 限制每批数量并校验跳过列表，供元数据与成就同步共用。
def _parse_batch_params() -> tuple[int, set[int]] | tuple[None, Any]:
    """Read {limit, skip_appids} for batch Steam sync endpoints."""
    data = request.get_json(silent=True)
    if data is None:
        data = {}
    if not isinstance(data, dict):
        return None, _error("request body must be a JSON object", 400)
    limit = _as_int(data.get("limit"), 10)
    raw_skip = data.get("skip_appids")
    if raw_skip is None:
        raw_skip = []
    if not isinstance(raw_skip, list):
        return None, _error("skip_appids must be a list", 400)
    # 客户端在批次请求间携带已完成或失败的 AppID，
    # 使本轮处理能够跳过暂时无法更新的游戏。
    skip_appids: set[int] = set()
    for value in raw_skip:
        appid = _as_appid(value)
        if appid is not None:
            skip_appids.add(appid)
    return limit, skip_appids


@bp.post("/steam/enrich")
def enrich_metadata():
    if not _session_steam_id():
        return _error("Steam login is required to enrich metadata", 401)

    from services import sync_service

    limit, skip_or_err = _parse_batch_params()
    if limit is None:
        return skip_or_err

    result = sync_service.enrich_steam_metadata(limit=limit, skip_appids=skip_or_err)
    return jsonify(
        {
            "processed": result.processed,
            "enriched": result.enriched,
            "failed": result.failed,
            "remaining": result.remaining,
            "rate_limited": result.rate_limited,
            "db_error": result.db_error,
            "skipped_appids": result.skipped_appids or [],
        }
    )


@bp.post("/steam/achievements")
# 成就同步使用当前会话或已配置的 Steam 身份。
def sync_achievements():
    steam_id64 = _session_steam_id() or steam_api.configured_steam_id()
    if not steam_id64:
        return _error("Steam login or STEAM_ID64 is required", 400)

    from services import sync_service

    limit, skip_or_err = _parse_batch_params()
    if limit is None:
        return skip_or_err

    result = sync_service.sync_steam_achievements(
        steam_id64=steam_id64, limit=limit, skip_appids=skip_or_err
    )
    return jsonify(
        {
            "processed": result.processed,
            "updated": result.updated,
            "no_achievements": result.no_achievements,
            "failed": result.failed,
            "remaining": result.remaining,
            "rate_limited": result.rate_limited,
            "db_error": result.db_error,
            "error_code": result.error_code,
            "message": result.message,
            "done_appids": result.done_appids or [],
            "failed_appids": result.failed_appids or [],
        }
    )


def register_error_handlers(app) -> None:
    """Keep database exceptions out of HTTP responses."""

    @app.errorhandler(GameError)
    def _handle_game_error(exc: GameError):
        return _error(exc.message, 400)

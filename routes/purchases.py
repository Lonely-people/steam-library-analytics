# 提供购买记录及导入预检、提交接口。
"""Purchase-record routes and the purchases page."""

from __future__ import annotations

from typing import Any

from flask import Blueprint, Response, jsonify, render_template, request

from services import purchase_import_service, purchase_service
from services.purchase_service import PurchaseError

bp = Blueprint("purchases", __name__)


def _error(message: str, status: int):
    return jsonify({"error": message}), status


def _json_default(value: Any):
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _purchase_to_dict(purchase: purchase_service.Purchase) -> dict[str, Any]:
    return {
        "purchase_id": purchase.purchase_id,
        "game_id": purchase.game_id,
        "game_name": purchase.game_name,
        "purchase_date": (
            purchase.purchase_date.isoformat() if purchase.purchase_date else None
        ),
        "paid_amount": str(purchase.paid_amount),
        "effective_amount": str(purchase.effective_amount),
        "purchase_type": purchase.purchase_type,
        "status": purchase.status,
        "notes": purchase.notes,
    }


def _cost_to_dict(summary: purchase_service.CostSummary) -> dict[str, Any]:
    per_hour = summary.cost_per_hour
    return {
        "game_id": getattr(summary, "game_id", None),
        "game_name": summary.game_name,
        "record_count": summary.record_count,
        "records_complete": summary.records_complete,
        "net_paid": str(summary.net_paid),
        "refunded_total": str(summary.refunded_total),
        "play_minutes": summary.play_minutes,
        "acquisition_type": summary.acquisition_type,
        "cost_state": summary.cost_state,
        "cost_per_hour": str(per_hour) if per_hour is not None else None,
    }


# --- page -------------------------------------------------------------------


@bp.get("/purchases")
def purchases_page():
    return render_template("purchases.html")


# --- API --------------------------------------------------------------------


@bp.get("/api/purchases")
def list_purchases():
    game_id = request.args.get("game_id")
    if game_id is not None:
        try:
            game_id = int(game_id)
        except ValueError:
            return _error("game_id must be an integer", 400)
    items = purchase_service.list_purchases(game_id=game_id)
    return jsonify({"items": [_purchase_to_dict(p) for p in items]})


@bp.post("/api/purchases")
def create_purchase():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("request body must be a JSON object", 400)
    try:
        purchase = purchase_service.create_purchase(data)
    except purchase_service.PurchaseValidationError as exc:
        return _error(exc.message, 400)
    return jsonify(_purchase_to_dict(purchase)), 201


@bp.put("/api/purchases/<int:purchase_id>")
def update_purchase(purchase_id: int):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("request body must be a JSON object", 400)
    try:
        purchase = purchase_service.update_purchase(purchase_id, data)
    except purchase_service.PurchaseNotFoundError as exc:
        return _error(exc.message, 404)
    except purchase_service.PurchaseValidationError as exc:
        return _error(exc.message, 400)
    return jsonify(_purchase_to_dict(purchase))


@bp.delete("/api/purchases/<int:purchase_id>")
def delete_purchase(purchase_id: int):
    try:
        purchase_service.delete_purchase(purchase_id)
    except purchase_service.PurchaseNotFoundError as exc:
        return _error(exc.message, 404)
    return jsonify({"deleted": purchase_id})


@bp.get("/api/games/<int:game_id>/cost")
def game_cost(game_id: int):
    try:
        summary = purchase_service.cost_summary(game_id)
    except purchase_service.PurchaseNotFoundError as exc:
        return _error(exc.message, 404)
    payload = _cost_to_dict(summary)
    payload["game_id"] = game_id
    return jsonify(payload)


# --- import -----------------------------------------------------------------


@bp.get("/api/purchases/import/template")
def import_template():
    """Download a blank CSV (with BOM) or JSON import template."""
    export_format = (request.args.get("format") or "csv").lower()
    if export_format == "csv":
        return Response(
            purchase_import_service.csv_template_bytes(),
            mimetype="text/csv",
            headers={
                "Content-Disposition": 'attachment; filename="purchases_template.csv"'
            },
        )
    if export_format == "json":
        return Response(
            purchase_import_service.json_template(),
            mimetype="application/json; charset=utf-8",
            headers={
                "Content-Disposition": 'attachment; filename="purchases_template.json"'
            },
        )
    return _error("format must be csv or json", 400)


def _import_content() -> tuple[str | None, str, str | None]:
    """Return (content, source_hint, error_message) from the request."""
    source_hint = request.values.get("source_hint", "auto") or "auto"
    if source_hint not in purchase_import_service.SOURCE_HINTS:
        return None, source_hint, "invalid source_hint"

    uploaded = request.files.get("file")
    if uploaded is not None and uploaded.filename:
        # 多读取一个字节，让 decode_content 能识别超限上传，
        # 同时避免将整个文件读入内存。
        raw = uploaded.stream.read(purchase_import_service.MAX_CONTENT_BYTES + 1)
        try:
            return purchase_import_service.decode_content(raw), source_hint, None
        except purchase_import_service.PurchaseImportFormatError as exc:
            return None, source_hint, exc.message

    data = request.get_json(silent=True)
    if isinstance(data, dict):
        content = data.get("content")
        source_hint = data.get("source_hint", source_hint) or "auto"
        if source_hint not in purchase_import_service.SOURCE_HINTS:
            return None, source_hint, "invalid source_hint"
        if not isinstance(content, str):
            return None, source_hint, "content must be a string"
        return content, source_hint, None

    content = request.form.get("content")
    if isinstance(content, str) and content:
        return content, source_hint, None
    return None, source_hint, "file or content is required"


@bp.post("/api/purchases/import/preview")
# 预检只解析和匹配记录，不写入购买数据。
def import_preview():
    content, source_hint, message = _import_content()
    if content is None:
        return _error(message or "file or content is required", 400)
    try:
        preview = purchase_import_service.build_preview(content, source_hint=source_hint)
    except purchase_import_service.PurchaseImportError as exc:
        return _error(exc.message, 400)
    return jsonify(preview)


@bp.post("/api/purchases/import/commit")
# 仅在用户确认后提交所选导入记录。
def import_commit():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("request body must be a JSON object", 400)
    try:
        result = purchase_import_service.commit_import(data.get("items"))
    except purchase_import_service.PurchaseImportValidationError as exc:
        return _error(exc.message, 400)
    return jsonify(result), 201


def register_error_handlers(app) -> None:
    @app.errorhandler(PurchaseError)
    def _handle_purchase_error(exc: PurchaseError):
        return _error(exc.message, 400)

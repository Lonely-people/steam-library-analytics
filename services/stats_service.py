# 从数据库聚合总览、成本排行和消费趋势。
"""按照 PLAN.md 第 7 节的定义聚合统计数据。

这里使用的统计口径：

* 游戏库范围为未隐藏的游戏。
* 未启动率为游玩时间为零的未隐藏游戏数除以未隐藏游戏总数。
* 多题材游戏的游玩时间平均分配到各题材，避免重复计数；无题材归入“未分类”。
* 每小时成本和付费吃灰统计仅包含购买记录明确标为完整且净支付大于零的游戏。
* 年度消费按 purchase_date 的自然年分组，仅统计未隐藏游戏的未退款金额。
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from database.db import get_connection

# 多个聚合查询共用的未隐藏范围。
_VISIBLE_ENTRIES = "COALESCE(e.is_hidden, FALSE) = FALSE"

# 每个游戏库条目的净支付金额：退款不计入。
_NET_PAID_SQL = (
    "COALESCE((SELECT SUM(CASE WHEN p.status = 'paid' THEN p.paid_amount ELSE 0 END) "
    "FROM steam.purchases p WHERE p.library_id = e.library_id), 0)"
)


def _money(value: Any) -> str:
    # 金额展示采用四舍五入；Python 默认的 ROUND_HALF_EVEN 会将 12.345 舍为 12.34。
    return str(Decimal(value or 0).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


# 分母为零时返回未知，避免将无数据误表示为零。
def _rate(numerator: int, denominator: int) -> float | None:
    # 空游戏库没有有意义的百分比，而不是 0%。
    if denominator <= 0:
        return None
    return round(numerator * 100.0 / denominator, 2)


@dataclass(frozen=True)
class Overview:
    total_games: int
    total_minutes: int
    known_spend: str
    incomplete_cost_games: int
    unstarted_count: int
    unstarted_rate: float | None
    visible_games: int
    hidden_games: int


def overview() -> Overview:
    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(f"""
                SELECT
                    count(*) AS visible_games,
                    COALESCE(SUM(COALESCE(e.play_minutes, 0)), 0) AS total_minutes,
                    count(*) FILTER (WHERE COALESCE(e.play_minutes, 0) = 0) AS unstarted,
                    COALESCE(SUM(CASE WHEN e.purchase_records_complete = TRUE THEN
                        (SELECT COALESCE(SUM(CASE WHEN p.status='paid'
                            THEN p.paid_amount ELSE 0 END), 0)
                         FROM steam.purchases p WHERE p.library_id = e.library_id)
                        ELSE 0 END), 0) AS known_spend,
                    count(*) FILTER (WHERE COALESCE(e.purchase_records_complete, FALSE) = FALSE)
                        AS incomplete_games
                FROM steam.library_entries e
                JOIN steam.games g ON g.game_id = e.game_id
                WHERE {_VISIBLE_ENTRIES}
            """)
            row = cur.fetchone()

            cur.execute(
                "SELECT count(*) FROM steam.library_entries e "
                "JOIN steam.games g ON g.game_id = e.game_id "
                "WHERE COALESCE(e.is_hidden, FALSE) = TRUE"
            )
            hidden = cur.fetchone()[0]
    finally:
        conn.close()

    visible, total_minutes, unstarted, known_spend, incomplete = row

    return Overview(
        total_games=int(visible),
        visible_games=int(visible),
        hidden_games=int(hidden),
        total_minutes=int(total_minutes),
        known_spend=_money(known_spend),
        incomplete_cost_games=int(incomplete),
        unstarted_count=int(unstarted),
        unstarted_rate=_rate(int(unstarted), int(visible)),
    )


def genre_breakdown() -> list[dict[str, Any]]:
    """计算各题材的游玩分钟数，将多题材游戏的时间平均分配。

    无题材游戏归入虚拟的“未分类”分组（genre_id 为 0），确保图表覆盖全部时间。
    """
    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(f"""
                SELECT e.game_id, COALESCE(e.play_minutes, 0) AS minutes,
                       gr.genre_id, gr.name_zh, gr.name_en
                FROM steam.library_entries e
                LEFT JOIN steam.game_genres gg ON gg.game_id = e.game_id
                LEFT JOIN steam.genres gr ON gr.genre_id = gg.genre_id
                WHERE {_VISIBLE_ENTRIES}
            """)
            rows = cur.fetchall()
    finally:
        conn.close()

    # 从查询结果统计每款游戏的题材数，确保时间分配与图表使用同一份数据。
    genre_count: dict[int, int] = {}
    for game_id, _minutes, genre_id, _zh, _en in rows:
        if genre_id is not None:
            genre_count[game_id] = genre_count.get(game_id, 0) + 1

    totals: dict[int, dict[str, Any]] = {}
    for game_id, minutes, genre_id, name_zh, name_en in rows:
        key = int(genre_id) if genre_id is not None else 0
        bucket = totals.setdefault(key, {
            "genre_id": key,
            "name_zh": name_zh if genre_id is not None else "",
            "name_en": name_en if genre_id is not None else "",
            "minutes": 0.0,
        })
        divisor = genre_count.get(game_id, 0) or 1
        bucket["minutes"] += float(minutes) / divisor

    items = sorted(totals.values(), key=lambda b: b["minutes"], reverse=True)
    # 各分组累加完毕后再舍入，避免逐游戏舍入造成累计误差。
    for item in items:
        item["minutes"] = round(item["minutes"], 2)
    return items


# 已知成本排行依赖购买记录完整性，并单独处理零成本。
def cost_ranking(*, order: str = "expensive") -> dict[str, list[dict[str, Any]]]:
    """返回付费游戏每小时成本排行、付费吃灰榜和零成本列表。

    仅包含购买记录完整的游戏。没有游玩时间的游戏无法计算每小时成本，
    因此单独列入吃灰榜，避免除以零。
    """
    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(f"""
                SELECT g.game_id, g.game_name,
                       COALESCE(e.play_minutes, 0) AS minutes,
                       {_NET_PAID_SQL} AS net_paid
                FROM steam.library_entries e
                JOIN steam.games g ON g.game_id = e.game_id
                WHERE {_VISIBLE_ENTRIES}
                  AND e.purchase_records_complete = TRUE
            """)
            rows = cur.fetchall()
    finally:
        conn.close()

    ranked = []
    idle = []
    zero_cost = []
    for game_id, name, minutes, net_paid in rows:
        net = Decimal(net_paid or 0).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        minutes = int(minutes)
        # 零净支出即使没有游玩时间也单独列出；吃灰榜只表示未玩的付费游戏。
        if net <= 0:
            zero_cost.append({
                "game_id": game_id,
                "game_name": name,
                "play_minutes": minutes,
                "net_paid": _money(net),
            })
            continue
        if minutes <= 0:
            idle.append({
                "game_id": game_id,
                "game_name": name,
                "net_paid": _money(net),
            })
            continue
        per_hour = (net * 60 / minutes).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        ranked.append({
            "game_id": game_id,
            "game_name": name,
            "play_minutes": minutes,
            "net_paid": _money(net),
            "cost_per_hour": _money(per_hour),
        })

    ranked.sort(key=lambda r: Decimal(r["cost_per_hour"]), reverse=(order != "cheap"))
    idle.sort(key=lambda r: Decimal(r["net_paid"]), reverse=True)
    zero_cost.sort(key=lambda r: r["game_name"])
    return {
        "ranked": ranked,
        "idle": idle,
        "zero_cost": zero_cost,
        "idle_total": _money(sum((Decimal(r["net_paid"]) for r in idle), Decimal(0))),
    }


# 按购买日期聚合消费，缺少日期的记录无法归入年份。
def yearly_spend() -> list[dict[str, Any]]:
    """按自然年统计净支付，排除退款和无日期的记录。

    与其他统计一样仅包含未隐藏条目，不计入用户隐藏的游戏。
    """
    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            # 即使购买记录不完整，此处仍统计有日期的记录；总览的 known_spend 范围更严格。
            cur.execute(f"""
                SELECT EXTRACT(YEAR FROM p.purchase_date)::int AS year,
                       SUM(p.paid_amount) AS paid,
                       SUM(CASE WHEN p.status = 'refunded' THEN p.paid_amount ELSE 0 END)
                           AS refunded,
                       count(*) AS records
                FROM steam.purchases p
                JOIN steam.library_entries e ON e.library_id = p.library_id
                WHERE p.purchase_date IS NOT NULL
                  AND {_VISIBLE_ENTRIES}
                GROUP BY EXTRACT(YEAR FROM p.purchase_date)
                ORDER BY year
            """)
            rows = cur.fetchall()
    finally:
        conn.close()

    items = []
    for year, paid, refunded, records in rows:
        net = Decimal(paid or 0) - Decimal(refunded or 0)
        items.append({
            "year": int(year),
            "net_paid": _money(net),
            "refunded": _money(refunded),
            "records": int(records),
        })
    return items


def undated_purchase_count() -> int:
    """统计未隐藏条目中没有日期的购买记录。"""
    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(f"""
                SELECT count(*)
                FROM steam.purchases p
                JOIN steam.library_entries e ON e.library_id = p.library_id
                WHERE p.purchase_date IS NULL
                  AND {_VISIBLE_ENTRIES}
            """)
            return cur.fetchone()[0]
    finally:
        conn.close()

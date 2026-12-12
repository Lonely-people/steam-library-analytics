# 解析用户提供的消费记录，预检匹配后再事务导入。
"""Purchase import: templates, parsing, preview matching and commit.

Three user-supplied sources share one pipeline: the CSV/JSON template, a
Steam purchase-history page the user saved (or copied as tab-separated
text), and JSON exported by a read-only snippet in the browser console.
The importer never logs in to Steam, never fetches account pages and never
derives a purchase price from the store page.

Parsing, name matching and duplicate detection are pure functions so they
can be tested without a database. Only ``load_game_options``,
``load_existing_fingerprints`` and ``commit_import`` touch the database.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from html.parser import HTMLParser
from typing import Any

from database.db import get_connection
from services import purchase_service

MAX_CONTENT_BYTES = 5 * 1024 * 1024
SOURCE_HINTS = ("auto", "steam_html", "csv", "json", "text")

PURCHASE_TYPES = purchase_service.PURCHASE_TYPES
PURCHASE_STATUSES = purchase_service.PURCHASE_STATUSES

CENT = Decimal("0.01")

_SKIPPED_KEYS = ("wallet_funding", "community_market")


class PurchaseImportError(Exception):
    """Base class for purchase-import failures."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class PurchaseImportValidationError(PurchaseImportError):
    """Raised when request data fails validation (HTTP 400)."""


class PurchaseImportFormatError(PurchaseImportValidationError):
    """Raised when the uploaded content cannot be parsed as any source."""


# --- money and dates --------------------------------------------------------


@dataclass(frozen=True)
class Money:
    amount: Decimal
    currency: str
    is_negative: bool
    raw_text: str


# Money symbols, longest first: a compound symbol must be tested before the
# bare one it contains ("US$"/"ARS$" before "S$", "CA$" before "A$", "JP¥"
# before "¥"). Matched as plain substrings against the upper-cased text.
_SYMBOL_MARKERS: tuple[tuple[str, str], ...] = (
    ("CDN$", "CAD"),
    ("ARS$", "ARS"),
    ("MX$", "MXN"),
    ("CA$", "CAD"),
    ("HK$", "HKD"),
    ("NT$", "TWD"),
    ("US$", "USD"),
    ("JP¥", "JPY"),
    ("CN¥", "CNY"),
    ("R$", "BRL"),
    ("C$", "CAD"),
    ("A$", "AUD"),
    ("S$", "SGD"),
    ("¥", "CNY"),
    ("￥", "CNY"),
    ("$", "USD"),
    ("€", "EUR"),
    ("£", "GBP"),
    ("₽", "RUB"),
    ("₩", "KRW"),
    ("฿", "THB"),
    ("₹", "INR"),
    ("₺", "TRY"),
    ("₴", "UAH"),
    ("₦", "NGN"),
    ("₫", "VND"),
    ("₱", "PHP"),
    ("ZŁ", "PLN"),  # zł, upper-cased for the comparison
)

# ISO codes that appear as standalone words in an amount cell. A code that
# is not listed here is still a currency marker, just one the importer
# cannot interpret, so it must never fall back to CNY.
_CURRENCY_CODE_ALIASES = {
    "RMB": "CNY",
    "CNY": "CNY",
    "USD": "USD",
    "HKD": "HKD",
    "TWD": "TWD",
    "EUR": "EUR",
    "GBP": "GBP",
    "JPY": "JPY",
    "RUB": "RUB",
    "ARS": "ARS",
    "CHF": "CHF",
    "PLN": "PLN",
    "KRW": "KRW",
    "THB": "THB",
    "IDR": "IDR",
    "BRL": "BRL",
    "MXN": "MXN",
    "CAD": "CAD",
    "AUD": "AUD",
    "SGD": "SGD",
    "INR": "INR",
    "TRY": "TRY",
    "UAH": "UAH",
    "NGN": "NGN",
    "VND": "VND",
    "PHP": "PHP",
}

_CURRENCY_CODE_RE = re.compile(r"\b[A-Z]{3}\b")
# "Rp" (Indonesian rupiah) is written as a two-letter prefix.
_IDR_RUPIAH_RE = re.compile(r"\bRP\b")
# Every currency symbol the importer knows, plus the ones it does not. When
# no known marker matched, any symbol here means the currency is unknown.
_MONEY_SYMBOL_RE = re.compile(r"[¥￥$€£₽₩฿₹₺₴₦₫₱₡¢₭₮₲₵₸₼₾₿¤]")

_AMOUNT_RE = re.compile(r"-?\d+(?:[.,]\d+)*")
_NEGATIVE_BEFORE_SYMBOL_RE = re.compile(r"-\s*[¥￥$€£₽₩฿₹₺₴₦₫₱]")
_NEGATIVE_AFTER_SYMBOL_RE = re.compile(r"[¥￥$€£₽₩฿₹₺₴₦₫₱]\s*-")


def _detect_currency(text: str) -> str:
    """Identify the currency of an amount cell.

    A bare number is treated as CNY. An explicit currency the importer does
    not know (an unlisted symbol or ISO code) returns ``"UNKNOWN"`` so the
    row is flagged for manual conversion instead of being silently booked as
    CNY, which would corrupt the stored cost.
    """
    upper = text.upper()
    for marker, code in _SYMBOL_MARKERS:
        if marker in upper:
            return code
    for token in _CURRENCY_CODE_RE.findall(upper):
        return _CURRENCY_CODE_ALIASES.get(token, "UNKNOWN")
    if _IDR_RUPIAH_RE.search(upper):
        return "IDR"
    if _MONEY_SYMBOL_RE.search(text):
        return "UNKNOWN"
    return "CNY"

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}

_ISO_DATE_RE = re.compile(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$")
_ZH_DATE_RE = re.compile(r"^(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日$")
_DMY_DATE_RE = re.compile(r"^(\d{1,2})\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})$")
_MDY_DATE_RE = re.compile(
    r"^([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})$", re.IGNORECASE
)


# 保留币种信息；无法确定的金额或币种不能当作零元。
def parse_money(text: str) -> Money:
    """Split a display amount into (absolute value, currency, sign)."""
    cleaned = " ".join(str(text).replace(" ", " ").split())
    if not cleaned:
        raise PurchaseImportFormatError("amount is empty")

    currency = _detect_currency(cleaned)

    match = _AMOUNT_RE.search(cleaned)
    if match is None:
        raise PurchaseImportFormatError(f"no amount found in {text!r}")
    raw_number = match.group(0)
    negative = (
        raw_number.startswith("-")
        or bool(_NEGATIVE_BEFORE_SYMBOL_RE.search(cleaned))
        or bool(_NEGATIVE_AFTER_SYMBOL_RE.search(cleaned))
    )
    raw_number = raw_number.lstrip("-")

    if "," in raw_number and "." in raw_number:
        # Both separators present: whichever is rightmost is the decimal
        # separator ("1,234.00" vs "1.234,50").
        if raw_number.rfind(",") > raw_number.rfind("."):
            raw_number = raw_number.replace(".", "").replace(",", ".")
        else:
            raw_number = raw_number.replace(",", "")
    elif "," in raw_number:
        parts = raw_number.split(",")
        if len(parts) > 1 and all(len(part) == 3 for part in parts[1:]):
            raw_number = "".join(parts)
        else:
            # Decimal comma (common outside the US/CN): 9,99 -> 9.99.
            raw_number = raw_number.replace(",", ".")

    try:
        amount = Decimal(raw_number)
    except InvalidOperation as exc:
        raise PurchaseImportFormatError(f"invalid amount {text!r}") from exc
    return Money(amount=abs(amount), currency=currency, is_negative=negative, raw_text=cleaned)


def parse_date(text: Any) -> dt.date | None:
    """Parse the date shapes the Steam history page uses in zh/en/ISO form.

    Returns ``None`` when the text is not a recognised date; callers decide
    whether that is an error (template) or a warning (scraped page).
    """
    if text is None:
        return None
    value = " ".join(str(text).replace(" ", " ").split())
    if not value:
        return None

    match = _ISO_DATE_RE.match(value)
    if match:
        year, month, day = (int(part) for part in match.groups())
    else:
        match = _ZH_DATE_RE.match(value)
        if match:
            year, month, day = (int(part) for part in match.groups())
        else:
            match = _DMY_DATE_RE.match(value)
            if match:
                day, month_name, year_text = match.groups()
                month = _MONTHS.get(month_name.lower()[:3])
                if month is None:
                    return None
                year, day = int(year_text), int(day)
            else:
                match = _MDY_DATE_RE.match(value)
                if not match:
                    return None
                month_name, day, year_text = match.groups()
                month = _MONTHS.get(month_name.lower()[:3])
                if month is None:
                    return None
                year, day = int(year_text), int(day)

    try:
        return dt.date(year, month, day)
    except ValueError:
        return None


def decode_content(raw: bytes) -> str:
    """Decode an upload as UTF-8, with a readable error for other encodings."""
    if len(raw) > MAX_CONTENT_BYTES:
        raise PurchaseImportFormatError("file exceeds the 5 MB limit")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise PurchaseImportFormatError("file must be UTF-8 encoded") from exc


def normalize_name(name: str) -> str:
    """Fold case, trademarks, separators and extra spaces for name matching."""
    value = re.sub(r"[™®©]", "", name)
    value = re.sub(r"[:：\-–—]", " ", value)
    value = " ".join(value.split())
    return value.casefold()


# --- parsed rows ------------------------------------------------------------


@dataclass
class ParsedItem:
    row_index: int
    raw_title: str
    item_names: list[str] = field(default_factory=list)
    steam_appid: int | None = None
    purchase_date: dt.date | None = None
    paid_amount: Decimal | None = None
    currency: str | None = "CNY"
    raw_amount_text: str = ""
    requires_cny_conversion: bool = False
    purchase_type: str = "base"
    status: str = "paid"
    notes: str | None = None
    # Imported rows are treated as complete unless the file says otherwise.
    # This is only a pre-checked default: the preview still lets the user
    # clear it per row before committing.
    mark_records_complete: bool = True
    is_bundle_hint: bool = False
    order_index: int = 0
    order_title: str | None = None
    warnings: list[str] = field(default_factory=list)


@dataclass
class ParseResult:
    detected_format: str
    items: list[ParsedItem]
    skipped_reasons: dict[str, int]
    row_count: int = 0


def _empty_skipped() -> dict[str, int]:
    return dict.fromkeys(_SKIPPED_KEYS, 0)


def _join_text(parts: Sequence[str]) -> str:
    return " ".join(
        collapsed
        for part in parts
        if part and (collapsed := " ".join(part.split()))
    )


# --- Steam history HTML -----------------------------------------------------


class _SteamHistoryHTMLParser(HTMLParser):
    """Collect the visible text of each ``tr.wallet_table_row`` cell.

    Only the four columns the importer needs are kept:
    ``wht_date``, ``wht_items``, ``wht_type`` and ``wht_total``. Products in
    ``wht_items`` are read both from ``<a>`` links and from plain ``<div>``
    blocks, because the live page lists one product per div with no link
    around it. A refund is a separate row whose type reads 退款/Refund; the
    struck-through original purchase keeps its paid record.
    """

    _CELLS = ("wht_date", "wht_items", "wht_type", "wht_total")

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[dict[str, Any]] = []
        self._row: dict[str, Any] | None = None
        self._cell: str | None = None  # keyed by class suffix: date/items/type/total
        self._chunks: list[str] = []
        self._link_chunks: list[str] | None = None
        self._links: list[str] = []
        # The live Steam page lists one product per <div> in wht_items and
        # does not wrap them in links, so div text is collected as well.
        self._block_names: list[str] = []
        self._block_chunks: list[str] | None = None
        # One entry per open <div> inside wht_items: True means that div is a
        # payment/refund label whose text must not be read as a product name.
        # A block only ends when the div stack empties, so a nested <div>
        # cannot reset it early.
        self._div_stack: list[bool] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        classes = set((dict(attrs).get("class") or "").split())
        if tag == "tr" and "wallet_table_row" in classes:
            self._row = dict.fromkeys(("date", "items", "type", "total"), "")
            self._row["links"] = []
            self._row["names"] = []
            self._cell = None
            self._chunks = []
            self._links = []
            self._link_chunks = None
            self._block_names = []
            self._block_chunks = None
            self._div_stack = []
        elif self._row is not None and tag == "td":
            self._cell = next(
                (name.removeprefix("wht_") for name in self._CELLS if name in classes),
                None,
            )
            self._chunks = []
            self._link_chunks = None
            self._block_chunks = None
            self._div_stack = []
        elif self._row is not None and tag == "a" and self._cell == "items":
            self._link_chunks = []
        elif self._row is not None and tag == "div" and self._cell == "items":
            if self._div_stack:
                # A div nested inside the current block: keep its text in the
                # open block; only the outermost div decides skip vs product.
                self._div_stack.append(self._div_stack[-1])
                return
            if "wth_item_refunded" in classes:
                # "退款" next to a title is a state label, not a product name.
                skip = True
                self._block_chunks = None
            elif "wth_payment" in classes:
                # Payment breakdown (e.g. "惊世奇珍") is not a product.
                skip = True
                self._block_chunks = None
            else:
                skip = False
                self._block_chunks = []
            self._div_stack.append(skip)

    def handle_data(self, data: str) -> None:
        if self._row is None or self._cell is None or not data.strip():
            return
        self._chunks.append(data.strip())
        if self._link_chunks is not None:
            self._link_chunks.append(data.strip())
        if self._block_chunks is not None:
            self._block_chunks.append(data.strip())

    def handle_endtag(self, tag: str) -> None:
        if self._row is None:
            return
        if tag == "a" and self._link_chunks is not None:
            name = _join_text(self._link_chunks)
            if name:
                self._links.append(name)
            self._link_chunks = None
        elif tag == "div" and self._cell == "items" and self._div_stack:
            skip = self._div_stack.pop()
            if self._div_stack:
                # Still inside a nested div; the block is not finished.
                return
            if not skip and self._block_chunks is not None:
                name = _join_text(self._block_chunks)
                if name and name not in self._block_names:
                    self._block_names.append(name)
                self._block_chunks = None
        elif tag == "td" and self._cell is not None:
            if self._cell == "items":
                self._row["links"] = list(self._links)
                self._row["names"] = list(self._block_names)
            self._row[self._cell] = _join_text(self._chunks)
            self._cell = None
            self._chunks = []
            self._link_chunks = None
            self._links = []
            self._block_names = []
            self._block_chunks = None
            self._div_stack = []
        elif tag == "tr":
            self.rows.append(self._row)
            self._row = None
            self._cell = None


_WALLET_MARKERS = (
    "wallet credit",
    "steam wallet",
    "向 steam 钱包充值",
    "充值钱包资金",
    "钱包充值",
    "钱包资金",
)
_MARKET_MARKERS = ("steam community market", "community market", "社区市场")
_GIFT_RE = re.compile(r"gift|礼物|赠礼", re.IGNORECASE)
# Text inside wht_items that labels a state rather than naming a product.
_NON_PRODUCT_RE = re.compile(
    r"^\s*(退款|已退款|refund(ed)?|已购买\s*[¥￥$]|wallet|钱包)", re.IGNORECASE
)
_DLC_RE = re.compile(
    r"dlc|season pass|soundtrack|expansion|add-?on|原声|资料片|追加内容", re.IGNORECASE
)


def _is_bundle(names: Sequence[str]) -> bool:
    """True when a multi-product order is one base game plus any DLC for it.

    Such an order is stored as a single bundled purchase of the base game;
    anything else (several base games, or DLC-only lines) is split per
    product so each can be bound separately.
    """
    if len(names) < 2:
        return False
    base = [name for name in names if not _DLC_RE.search(name)]
    return len(base) == 1
_REFUND_RE = re.compile(r"refund|退款", re.IGNORECASE)


def _skip_reason(type_text: str, items_text: str) -> str | None:
    combined = f"{type_text} {items_text}".casefold()
    if any(marker in combined for marker in _WALLET_MARKERS):
        return "wallet_funding"
    if any(marker in combined for marker in _MARKET_MARKERS):
        return "community_market"
    return None


def _quantise(amount: Decimal) -> Decimal:
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


# 组合包金额按分分配，保证分摊后的总额与原交易一致。
def _split_amounts(total: Decimal | None, count: int) -> list[Decimal | None]:
    """Split one order total into equal, cent-accurate per-product amounts.

    The remainder goes to the last item so the parts always add up to the
    order total; the user can still adjust each amount in the preview.
    """
    if total is None or count <= 0:
        return [None] * count
    share = _quantise(total / count)
    amounts = [share] * (count - 1)
    amounts.append(_quantise(total - share * (count - 1)))
    return amounts


def _transaction_items(
    *,
    row_index: int,
    date_text: str,
    items_text: str,
    item_names: Sequence[str],
    type_text: str,
    total_text: str,
) -> tuple[list[ParsedItem], str | None]:
    """Turn one Steam history row into one parsed item per distinct product.

    A single order can list several products (base game plus DLC, or a
    multi-game pack) under one total. Each product becomes its own row so a
    purchase can be bound to its own game, while the shared total is kept as
    display context only: no amount is allocated automatically, because the
    importer must never invent a per-item price.

    A row whose only items are a base game and a DLC for it is treated as a
    bundled purchase of the base game (``purchase_type = "bundle"``).
    """
    reason = _skip_reason(type_text, items_text)
    if reason is not None:
        return [], reason

    names: list[str] = []
    for name in item_names:
        cleaned = name.strip()
        # Repeat blocks in one row are the same product, not two purchases.
        if cleaned and cleaned not in names and not _NON_PRODUCT_RE.search(cleaned):
            names.append(cleaned)
    if not names and items_text.strip():
        names = [items_text.strip()]

    # Full product list is captured before a base+DLC pair collapses into a
    # single bundled record, so the order description can still list both.
    full_order_title = " / ".join(names)
    product_count = len(names)

    money: Money | None = None
    total_text = total_text.strip()
    amount_unreadable = bool(total_text)
    if total_text:
        try:
            money = parse_money(total_text)
            amount_unreadable = False
        except PurchaseImportFormatError:
            pass

    currency: str | None = None
    total_amount: Decimal | None = None
    requires_conversion = False
    unknown_currency = False
    if money is not None:
        currency = money.currency
        if money.currency == "CNY":
            total_amount = _quantise(money.amount)
        elif money.currency == "UNKNOWN":
            # The amount is readable but its currency is not; booking it as
            # CNY would silently corrupt the stored cost, so leave it for the
            # user to convert from the original text.
            requires_conversion = True
            unknown_currency = True
        else:
            requires_conversion = True

    parsed_date = parse_date(date_text)

    status = "paid"
    if _REFUND_RE.search(type_text) or (money is not None and money.is_negative):
        status = "refunded"

    if len(names) > 1 and _is_bundle(names):
        purchase_type = "bundle"
        # The base game owns the record even when the DLC is listed first.
        names = [name for name in names if not _DLC_RE.search(name)]
    else:
        purchase_type = "base"

    notes = type_text.strip() or None
    if _GIFT_RE.search(f"{type_text} {items_text}"):
        notes = f"{notes} · gift" if notes else "gift"

    split = len(names) > 1
    if purchase_type == "bundle" or split:
        notes = (
            f"{notes} · order: {full_order_title}" if notes
            else f"order: {full_order_title}"
        )
    amounts = _split_amounts(total_amount, len(names)) if split else [total_amount]
    items: list[ParsedItem] = []
    for position, name in enumerate(names):
        warnings: list[str] = []
        if split:
            warnings.append("order_split")
            if total_amount is not None:
                warnings.append("amount_allocated")
        if money is None:
            warnings.append("amount_unreadable" if amount_unreadable else "amount_missing")
        else:
            if money.amount != _quantise(money.amount):
                warnings.append("amount_rounded")
            if requires_conversion:
                warnings.append("currency_conversion_required")
                if unknown_currency:
                    warnings.append("currency_unknown")
        if date_text.strip() and parsed_date is None:
            warnings.append("unrecognised_date")
        if purchase_type == "bundle":
            warnings.append("bundle_pair")
        elif purchase_type == "base" and _DLC_RE.search(name):
            warnings.append("dlc_suspected")

        item_type = purchase_type
        if item_type != "bundle" and _DLC_RE.search(name):
            item_type = "dlc"

        items.append(
            ParsedItem(
                row_index=row_index,
                raw_title=name,
                item_names=[name],
                purchase_date=parsed_date,
                paid_amount=amounts[position],
                currency=currency,
                raw_amount_text=total_text,
                requires_cny_conversion=requires_conversion,
                purchase_type=item_type,
                status=status,
                notes=notes,
                is_bundle_hint=purchase_type == "bundle" or split,
                order_index=position if split else 0,
                order_title=full_order_title if product_count > 1 else None,
                warnings=warnings,
            )
        )
    return items, None


# 解析用户自行提供的 Steam 历史页面，不发起登录抓取。
def parse_steam_html(content: str) -> ParseResult:
    parser = _SteamHistoryHTMLParser()
    parser.feed(content)
    parser.close()
    if not parser.rows:
        raise PurchaseImportFormatError("no Steam purchase-history rows found in the HTML")

    items: list[ParsedItem] = []
    skipped = _empty_skipped()
    for row_index, row in enumerate(parser.rows, start=1):
        parsed, reason = _transaction_items(
            row_index=row_index,
            date_text=str(row["date"]),
            items_text=str(row["items"]),
            item_names=list(row.get("names") or row["links"]),
            type_text=str(row["type"]),
            total_text=str(row["total"]),
        )
        if reason is not None:
            skipped[reason] += 1
        items.extend(parsed)
    return ParseResult("steam_html", items, skipped, row_count=len(parser.rows))


# --- pasted tab-separated text ---------------------------------------------


def _find_column(headers: Sequence[str], names: Sequence[str]) -> int | None:
    for index, header in enumerate(headers):
        if any(name in header for name in names):
            return index
    return None


def _cell(columns: Sequence[str], index: int | None) -> str:
    if index is None or index >= len(columns):
        return ""
    return columns[index].strip()


def _group_pasted_rows(lines: Sequence[str]) -> list[str]:
    """Merge physical lines into logical rows.

    Copying the Steam history table to the clipboard puts every product
    ``<div>`` of a multi-product order on its own line, so one logical row
    (fixed tab-separated cells) can span several physical lines. Steam rows
    always begin with a date, and the wrapped lines inside a cell do not, so
    a physical line whose first cell parses as a date starts a new row; every
    other line continues the current one.
    """
    rows: list[str] = []
    current: list[str] = []
    for line in lines:
        starts_row = parse_date(line.split("\t", 1)[0]) is not None
        if starts_row and current:
            rows.append("\n".join(current))
            current = [line]
        else:
            current.append(line)
    if current:
        rows.append("\n".join(current))
    return rows


# 兼容用户从消费历史复制的多行表格文本。
def parse_pasted_text(content: str) -> ParseResult:
    lines = [
        line
        for line in content.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if not lines:
        raise PurchaseImportFormatError("text content is empty")
    if "\t" not in lines[0]:
        raise PurchaseImportFormatError("pasted text must be tab-separated")

    headers = [header.strip().lower() for header in lines[0].split("\t")]
    date_col = _find_column(headers, ("date", "日期"))
    items_col = _find_column(headers, ("items", "物品", "项目"))
    type_col = _find_column(headers, ("type", "类型"))
    total_col = _find_column(headers, ("total", "总额", "金额"))
    has_header = None not in (date_col, items_col, type_col, total_col)
    data_lines = lines[1:] if has_header else lines

    logical_rows = _group_pasted_rows(data_lines)
    items: list[ParsedItem] = []
    skipped = _empty_skipped()
    for row_index, logical in enumerate(logical_rows, start=1):
        columns = logical.split("\t")
        if len(columns) < 4:
            raise PurchaseImportFormatError(
                f"line {row_index}: expected at least 4 tab-separated columns"
            )
        if not has_header:
            # The visible Steam table order: Date, Items, Type, Total. The
            # live page adds a base-price cell before the total, so the total
            # is the last column whatever the row width is.
            date_col, items_col, type_col, total_col = 0, 1, 2, len(columns) - 1
        items_cell = _cell(columns, items_col)
        # Multiple products in one order sit on separate lines inside the
        # items cell; each is a distinct product, not one long title.
        item_names = [part.strip() for part in items_cell.split("\n") if part.strip()]
        items_text = " / ".join(item_names)
        parsed, reason = _transaction_items(
            row_index=row_index,
            date_text=_cell(columns, date_col),
            items_text=items_text,
            item_names=item_names,
            type_text=_cell(columns, type_col),
            total_text=_cell(columns, total_col),
        )
        if reason is not None:
            skipped[reason] += 1
        items.extend(parsed)
    return ParseResult("text", items, skipped, row_count=len(logical_rows))


# --- CSV / JSON template ----------------------------------------------------

_CSV_HEADER_ALIASES = {
    "steam_appid": "steam_appid",
    "appid": "steam_appid",
    "app_id": "steam_appid",
    "steam_app_id": "steam_appid",
    "game_name": "game_name",
    "name": "game_name",
    "title": "game_name",
    "游戏名称": "game_name",
    "游戏名": "game_name",
    "名称": "game_name",
    "purchase_date": "purchase_date",
    "date": "purchase_date",
    "购买日期": "purchase_date",
    "日期": "purchase_date",
    "paid_amount": "paid_amount",
    "amount": "paid_amount",
    "price": "paid_amount",
    "实付金额": "paid_amount",
    "金额": "paid_amount",
    "价格": "paid_amount",
    "currency": "currency",
    "币种": "currency",
    "货币": "currency",
    "purchase_type": "purchase_type",
    "type": "purchase_type",
    "类型": "purchase_type",
    "status": "status",
    "状态": "status",
    "mark_records_complete": "mark_records_complete",
    "records_complete": "mark_records_complete",
    "消费记录完整": "mark_records_complete",
    "记录完整": "mark_records_complete",
    "notes": "notes",
    "note": "notes",
    "remark": "notes",
    "备注": "notes",
}

_CSV_COLUMNS = (
    "steam_appid",
    "game_name",
    "purchase_date",
    "paid_amount",
    "currency",
    "purchase_type",
    "status",
    "mark_records_complete",
    "notes",
)

_TEMPLATE_MARKERS = {
    "game_name", "name", "title", "游戏名称", "游戏名", "名称",
    "paid_amount", "amount", "price", "实付金额", "金额", "价格",
}
_TRANSACTION_MARKERS = {"total", "total_amount", "总额", "wht_total"}


def _normalise_header(value: str) -> str:
    return re.sub(r"[\s\-]+", "_", value.replace("﻿", "").strip().lower())


def _strip_comment_lines(text: str) -> str:
    return "\n".join(
        line for line in text.splitlines() if not line.lstrip().startswith("#")
    )


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value).strip()


def _canonical_fields(mapping: Mapping[str, Any]) -> dict[str, str]:
    fields: dict[str, str] = {}
    for key, value in mapping.items():
        canonical = _CSV_HEADER_ALIASES.get(_normalise_header(str(key)))
        if canonical is not None and canonical not in fields:
            fields[canonical] = _as_text(value)
    return fields


def _parse_appid(text: str, row_index: int) -> int | None:
    if not text.strip():
        return None
    try:
        value = int(text.strip())
    except ValueError as exc:
        raise PurchaseImportFormatError(f"row {row_index}: steam_appid must be an integer") from exc
    if value <= 0:
        raise PurchaseImportFormatError(f"row {row_index}: steam_appid must be positive")
    return value


def _strict_date(text: str, row_index: int) -> dt.date | None:
    if not text.strip():
        return None
    value = parse_date(text)
    if value is None:
        raise PurchaseImportFormatError(f"row {row_index}: invalid purchase_date {text!r}")
    return value


def _normalise_currency(text: str, row_index: int) -> str:
    code = text.strip().upper()
    if not code:
        return "CNY"
    if code == "RMB":
        return "CNY"
    if not re.fullmatch(r"[A-Z]{3}", code):
        raise PurchaseImportFormatError(f"row {row_index}: invalid currency {text!r}")
    return code


def _parse_bool(
    text: str, row_index: int, field_name: str, *, default: bool = False
) -> bool:
    value = text.strip().lower()
    if not value:
        return default
    if value in ("true", "1", "yes", "y", "是"):
        return True
    if value in ("false", "0", "no", "n", "否"):
        return False
    raise PurchaseImportFormatError(f"row {row_index}: {field_name} must be true or false")


def _template_item(
    *,
    row_index: int,
    game_name: str,
    steam_appid_text: str,
    purchase_date_text: str,
    paid_amount_text: str,
    currency_text: str,
    purchase_type_text: str,
    status_text: str,
    notes_text: str,
    complete_text: str,
) -> ParsedItem:
    name = game_name.strip()
    appid = _parse_appid(steam_appid_text, row_index)
    if not name and appid is None:
        raise PurchaseImportFormatError(
            f"row {row_index}: game_name or steam_appid is required"
        )
    if not paid_amount_text.strip():
        raise PurchaseImportFormatError(f"row {row_index}: paid_amount is required")

    try:
        money = parse_money(paid_amount_text)
    except PurchaseImportFormatError as exc:
        raise PurchaseImportFormatError(f"row {row_index}: {exc.message}") from exc
    if money.is_negative:
        raise PurchaseImportFormatError(
            f"row {row_index}: paid_amount cannot be negative; use status=refunded"
        )
    try:
        amount = purchase_service._parse_amount(str(money.amount))
    except purchase_service.PurchaseValidationError as exc:
        raise PurchaseImportFormatError(f"row {row_index}: {exc.message}") from exc
    amount = amount.quantize(CENT)

    currency = (
        _normalise_currency(currency_text, row_index)
        if currency_text.strip() else money.currency
    )
    purchase_date = _strict_date(purchase_date_text, row_index)

    purchase_type = (purchase_type_text.strip() or "base").lower()
    if purchase_type not in PURCHASE_TYPES:
        raise PurchaseImportFormatError(
            f"row {row_index}: purchase_type must be base, dlc or bundle"
        )
    status = (status_text.strip() or "paid").lower()
    if status not in PURCHASE_STATUSES:
        raise PurchaseImportFormatError(f"row {row_index}: status must be paid or refunded")
    # An omitted CSV/JSON column or blank cell means "complete"; an explicit
    # false still wins, so a file can opt specific rows out.
    mark_complete = _parse_bool(
        complete_text, row_index, "mark_records_complete", default=True
    )

    warnings: list[str] = []
    paid_amount: Decimal | None
    if currency == "CNY":
        paid_amount = amount
        requires_conversion = False
    else:
        paid_amount = None
        requires_conversion = True
        warnings.append("currency_conversion_required")
        if currency == "UNKNOWN":
            warnings.append("currency_unknown")

    return ParsedItem(
        row_index=row_index,
        raw_title=name or f"AppID {appid}",
        item_names=[name] if name else [],
        steam_appid=appid,
        purchase_date=purchase_date,
        paid_amount=paid_amount,
        currency=currency,
        raw_amount_text=paid_amount_text.strip(),
        requires_cny_conversion=requires_conversion,
        purchase_type=purchase_type,
        status=status,
        notes=notes_text.strip() or None,
        mark_records_complete=mark_complete,
        warnings=warnings,
    )


def parse_csv(content: str) -> ParseResult:
    reader = csv.reader(io.StringIO(_strip_comment_lines(content)))
    rows = [row for row in reader if any(cell.strip() for cell in row)]
    if not rows:
        raise PurchaseImportFormatError("CSV content is empty")

    columns: dict[str, int] = {}
    for index, header in enumerate(rows[0]):
        canonical = _CSV_HEADER_ALIASES.get(_normalise_header(header))
        if canonical is not None and canonical not in columns:
            columns[canonical] = index
    if "game_name" not in columns and "steam_appid" not in columns:
        raise PurchaseImportFormatError("CSV header must include game_name or steam_appid")
    if "paid_amount" not in columns:
        raise PurchaseImportFormatError("CSV header must include paid_amount")

    def value(row: Sequence[str], field_name: str) -> str:
        index = columns.get(field_name)
        if index is None or index >= len(row):
            return ""
        return row[index].strip()

    items: list[ParsedItem] = []
    for row_index, row in enumerate(rows[1:], start=1):
        items.append(
            _template_item(
                row_index=row_index,
                game_name=value(row, "game_name"),
                steam_appid_text=value(row, "steam_appid"),
                purchase_date_text=value(row, "purchase_date"),
                paid_amount_text=value(row, "paid_amount"),
                currency_text=value(row, "currency"),
                purchase_type_text=value(row, "purchase_type"),
                status_text=value(row, "status"),
                notes_text=value(row, "notes"),
                complete_text=value(row, "mark_records_complete"),
            )
        )
    return ParseResult("csv", items, _empty_skipped(), row_count=len(rows) - 1)


def _first_value(mapping: Mapping[str, Any], names: Sequence[str]) -> Any:
    for name in names:
        if name in mapping:
            return mapping[name]
    return None


def _transaction_from_mapping(
    mapping: Mapping[str, Any], row_index: int
) -> tuple[list[ParsedItem], str | None]:
    items_value = _first_value(mapping, ("items", "item", "game_name", "物品", "项目"))
    if isinstance(items_value, (list, tuple)):
        item_names = [_as_text(value) for value in items_value]
        items_text = " / ".join(name for name in item_names if name)
    else:
        items_text = _as_text(items_value)
        item_names = [items_text] if items_text else []
    return _transaction_items(
        row_index=row_index,
        date_text=_as_text(_first_value(mapping, ("date", "purchase_date", "日期"))),
        items_text=items_text,
        item_names=item_names,
        type_text=_as_text(_first_value(mapping, ("type", "transaction_type", "类型"))),
        total_text=_as_text(
            _first_value(mapping, ("total", "total_amount", "amount", "总额", "金额"))
        ),
    )


def parse_json(content: str) -> ParseResult:
    try:
        data = json.loads(content)
    except json.JSONDecodeError as exc:
        raise PurchaseImportFormatError(f"invalid JSON: {exc.msg}") from exc

    if isinstance(data, Mapping):
        rows = data.get("items")
        if not isinstance(rows, list):
            raise PurchaseImportFormatError('JSON must contain an "items" list')
    elif isinstance(data, list):
        rows = data
    else:
        raise PurchaseImportFormatError("JSON must be an object or a list")

    items: list[ParsedItem] = []
    skipped = _empty_skipped()
    for row_index, row in enumerate(rows, start=1):
        if not isinstance(row, Mapping):
            raise PurchaseImportFormatError(f"row {row_index}: must be a JSON object")
        keys = {_normalise_header(str(key)) for key in row}
        is_transaction = bool(keys & _TRANSACTION_MARKERS) and "paid_amount" not in keys
        if is_transaction or not (keys & _TEMPLATE_MARKERS):
            parsed, reason = _transaction_from_mapping(row, row_index)
            if reason is not None:
                skipped[reason] += 1
            items.extend(parsed)
            continue

        fields = _canonical_fields(row)
        items.append(
            _template_item(
                row_index=row_index,
                game_name=fields.get("game_name", ""),
                steam_appid_text=fields.get("steam_appid", ""),
                purchase_date_text=fields.get("purchase_date", ""),
                paid_amount_text=fields.get("paid_amount", ""),
                currency_text=fields.get("currency", ""),
                purchase_type_text=fields.get("purchase_type", ""),
                status_text=fields.get("status", ""),
                notes_text=fields.get("notes", ""),
                complete_text=fields.get("mark_records_complete", ""),
            )
        )
    return ParseResult("json", items, skipped, row_count=len(rows))


# --- format detection and dispatch -----------------------------------------


# 根据内容识别导入格式，避免依赖文件扩展名。
def detect_format(content: str) -> str:
    sample = content.replace("﻿", "")
    stripped = sample.lstrip()
    if not stripped:
        raise PurchaseImportFormatError("content is empty")
    if stripped[0] in "{[":
        return "json"
    lowered = stripped[:5000].lower()
    if "wallet_table_row" in lowered or "<html" in lowered or "<table" in lowered:
        return "steam_html"
    first_line = next(
        (
            line for line in stripped.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ),
        "",
    )
    if "\t" in first_line:
        return "text"
    return "csv"


def parse_import(content: str, *, source_hint: str = "auto") -> ParseResult:
    if source_hint not in SOURCE_HINTS:
        raise PurchaseImportValidationError("invalid source_hint")
    if not isinstance(content, str) or not content.strip():
        raise PurchaseImportFormatError("content is empty")
    if len(content.encode("utf-8")) > MAX_CONTENT_BYTES:
        raise PurchaseImportFormatError("content exceeds the 5 MB limit")

    detected = detect_format(content) if source_hint == "auto" else source_hint
    if detected == "steam_html":
        return parse_steam_html(content)
    if detected == "text":
        return parse_pasted_text(content)
    if detected == "json":
        return parse_json(content)
    return parse_csv(content)


# --- templates --------------------------------------------------------------


def csv_template() -> str:
    """Header-only CSV template; callers prepend a UTF-8 BOM for Excel."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(_CSV_COLUMNS)
    return buffer.getvalue()


def csv_template_bytes() -> bytes:
    return ("﻿" + csv_template()).encode("utf-8")


def json_template() -> str:
    """Empty JSON template plus a header object documenting the fields.

    A populated placeholder row would be invalid (no game to bind), so the
    template ships an empty list and a ``_fields`` guide instead.
    """
    sample = {
        "_fields": {
            "steam_appid": "optional integer; exact Steam match",
            "game_name": "required unless steam_appid is given",
            "purchase_date": "YYYY-MM-DD or empty",
            "paid_amount": "non-negative amount, at most 2 decimals",
            "currency": "CNY (default); other codes require manual conversion",
            "purchase_type": "base | dlc | bundle",
            "status": "paid | refunded",
            "mark_records_complete": "true | false",
            "notes": "optional text",
        },
        "items": [],
    }
    return json.dumps(sample, ensure_ascii=False, indent=2) + "\n"


# --- game matching and duplicate detection ---------------------------------


@dataclass(frozen=True)
class GameOption:
    game_id: int
    game_name: str
    steam_appid: int | None
    source: str
    is_hidden: bool
    purchase_records_complete: bool


def _row_date(value: Any) -> dt.date | None:
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    return None


# 使用规范化字段识别重复记录，供预检阶段提示。
def _fingerprint(
    game_id: int,
    purchase_date: Any,
    amount: Any,
    purchase_type: str,
    status: str,
) -> tuple[int, str | None, str, str, str]:
    # Notes are deliberately excluded: they describe a purchase but do not
    # distinguish it for the preview's possible-duplicate warning.
    if isinstance(purchase_date, (dt.date, dt.datetime)):
        date_text = _row_date(purchase_date).isoformat() if _row_date(purchase_date) else None
    elif isinstance(purchase_date, str):
        date_text = purchase_date or None
    else:
        date_text = None
    return (
        int(game_id),
        date_text,
        str(Decimal(str(amount)).quantize(CENT)),
        purchase_type,
        status,
    )


class _GameIndex:
    def __init__(self, games: Sequence[GameOption]) -> None:
        self._by_appid: dict[int, list[GameOption]] = {}
        self._by_name: dict[str, list[GameOption]] = {}
        for game in games:
            if game.steam_appid is not None:
                self._by_appid.setdefault(game.steam_appid, []).append(game)
            self._by_name.setdefault(normalize_name(game.game_name), []).append(game)

    def match(self, item: ParsedItem) -> tuple[int | None, str | None, str, list[int]]:
        # Prefer an exact AppID match; if none exists, try normalized names
        # and require a single candidate before selecting a game.
        if item.steam_appid is not None:
            hits = self._by_appid.get(item.steam_appid, [])
            if len(hits) == 1:
                return hits[0].game_id, hits[0].game_name, "matched", [hits[0].game_id]
            if len(hits) > 1:
                return None, None, "ambiguous", sorted(hit.game_id for hit in hits)

        names = item.item_names or ([item.raw_title] if item.raw_title else [])
        candidates: dict[int, GameOption] = {}
        for name in names:
            for hit in self._by_name.get(normalize_name(name), []):
                candidates[hit.game_id] = hit
        if len(candidates) == 1:
            hit = next(iter(candidates.values()))
            return hit.game_id, hit.game_name, "matched", [hit.game_id]
        if len(candidates) > 1:
            return None, None, "ambiguous", sorted(candidates)
        return None, None, "unmatched", []


def load_game_options() -> list[GameOption]:
    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "SELECT g.game_id, g.game_name, g.steam_appid, g.source, "
                "COALESCE(e.is_hidden, FALSE), COALESCE(e.purchase_records_complete, FALSE) "
                "FROM steam.games g "
                "LEFT JOIN steam.library_entries e ON e.game_id = g.game_id "
                "ORDER BY g.game_name"
            )
            rows = cur.fetchall()
    finally:
        conn.close()
    return [
        GameOption(
            game_id=row[0],
            game_name=row[1],
            steam_appid=row[2],
            source=row[3],
            is_hidden=bool(row[4]),
            purchase_records_complete=bool(row[5]),
        )
        for row in rows
    ]


def load_existing_fingerprints() -> list[tuple[int, str | None, str, str, str]]:
    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "SELECT e.game_id, p.purchase_date, p.paid_amount, "
                "p.purchase_type, p.status "
                "FROM steam.purchases p "
                "JOIN steam.library_entries e ON e.library_id = p.library_id"
            )
            rows = cur.fetchall()
    finally:
        conn.close()
    return [
        _fingerprint(row[0], row[1], row[2], row[3], row[4])
        for row in rows
    ]


@dataclass
class PreviewItem:
    item: ParsedItem
    matched_game_id: int | None
    matched_game_name: str | None
    match_status: str
    candidate_game_ids: list[int]
    is_duplicate: bool = False
    duplicate_source: str | None = None
    selected: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "row_index": self.item.row_index,
            "raw_title": self.item.raw_title,
            "steam_appid": self.item.steam_appid,
            "matched_game_id": self.matched_game_id,
            "matched_game_name": self.matched_game_name,
            "match_status": self.match_status,
            "candidate_game_ids": list(self.candidate_game_ids),
            "purchase_date": (
                self.item.purchase_date.isoformat() if self.item.purchase_date else None
            ),
            "paid_amount": (
                str(self.item.paid_amount) if self.item.paid_amount is not None else None
            ),
            "currency": self.item.currency,
            "raw_amount_text": self.item.raw_amount_text,
            "requires_cny_conversion": self.item.requires_cny_conversion,
            "purchase_type": self.item.purchase_type,
            "status": self.item.status,
            "notes": self.item.notes,
            "mark_records_complete": self.item.mark_records_complete,
            "is_duplicate": self.is_duplicate,
            "duplicate_source": self.duplicate_source,
            "is_bundle_hint": self.item.is_bundle_hint,
            "order_title": self.item.order_title,
            "order_index": self.item.order_index,
            "selected": self.selected,
            "warnings": list(self.item.warnings),
        }


# 匹配游戏并标记问题与重复项，此阶段不写入数据库。
def build_preview(
    content: str,
    *,
    source_hint: str = "auto",
    games: Sequence[GameOption] | None = None,
    existing_fingerprints: Sequence[Sequence[Any]] | None = None,
) -> dict[str, Any]:
    """Parse content and match it against the library, without writing.

    ``games`` and ``existing_fingerprints`` default to a database read;
    tests pass them in to exercise the pure matching logic.
    """
    parsed = parse_import(content, source_hint=source_hint)
    if games is None:
        games = load_game_options()
    if existing_fingerprints is None:
        existing_fingerprints = load_existing_fingerprints()

    existing = [
        _fingerprint(row[0], row[1], row[2], row[3], row[4])
        for row in existing_fingerprints
    ]
    existing_set = {tuple(row) for row in existing}
    index = _GameIndex(games)
    seen_in_batch: set[tuple[Any, ...]] = set()

    preview_items: list[PreviewItem] = []
    for item in parsed.items:
        game_id, game_name, match_status, candidates = index.match(item)
        fingerprint = (
            _fingerprint(
                game_id,
                item.purchase_date,
                item.paid_amount,
                item.purchase_type,
                item.status,
            )
            if game_id is not None and item.paid_amount is not None
            else None
        )

        is_duplicate = False
        duplicate_source = None
        if fingerprint is not None:
            if fingerprint in existing_set:
                is_duplicate = True
                duplicate_source = "database"
            elif fingerprint in seen_in_batch:
                is_duplicate = True
                duplicate_source = "batch"

        ready = (
            match_status == "matched"
            and item.paid_amount is not None
            and not item.requires_cny_conversion
            and not is_duplicate
        )
        # Only rows selected by default can make a later row a batch duplicate;
        # rows requiring user input must not suppress an otherwise ready row.
        if ready and fingerprint is not None:
            seen_in_batch.add(fingerprint)

        preview_items.append(
            PreviewItem(
                item=item,
                matched_game_id=game_id,
                matched_game_name=game_name,
                match_status=match_status,
                candidate_game_ids=candidates,
                is_duplicate=is_duplicate,
                duplicate_source=duplicate_source,
                selected=ready,
            )
        )

    selected_count = sum(1 for row in preview_items if row.selected)
    skipped_total = sum(parsed.skipped_reasons.values())
    needs_binding = sum(
        1 for row in preview_items if row.match_status in ("unmatched", "ambiguous")
    )
    summary = {
        "total_parsed": len(parsed.items) + skipped_total,
        "source_rows": parsed.row_count,
        "ready_count": selected_count,
        "duplicate_count": sum(1 for row in preview_items if row.is_duplicate),
        "unmatched_count": needs_binding,
        "foreign_currency_count": sum(
            1 for row in preview_items if row.item.requires_cny_conversion
        ),
        "skipped_non_game_count": skipped_total,
    }

    return {
        "detected_format": parsed.detected_format,
        "summary": summary,
        "skipped_reasons": dict(parsed.skipped_reasons),
        "items": [row.to_dict() for row in preview_items],
        "games": [
            {
                "game_id": game.game_id,
                "game_name": game.game_name,
                "steam_appid": game.steam_appid,
                "source": game.source,
                "is_hidden": game.is_hidden,
                "purchase_records_complete": game.purchase_records_complete,
            }
            for game in sorted(games, key=lambda game: game.game_name.casefold())
        ],
        "existing_fingerprints": [list(row) for row in existing],
    }


# --- commit -----------------------------------------------------------------


@dataclass(frozen=True)
class _CommitRow:
    game_id: int
    purchase_date: dt.date | None
    paid_amount: Decimal
    purchase_type: str
    status: str
    notes: str | None
    mark_records_complete: bool


def _validate_commit_items(items: Any) -> list[_CommitRow]:
    if not isinstance(items, list) or not items:
        raise PurchaseImportValidationError("items must be a non-empty list")

    rows: list[_CommitRow] = []
    for number, entry in enumerate(items, start=1):
        if not isinstance(entry, Mapping):
            raise PurchaseImportValidationError(f"item {number} must be an object")
        game_id = entry.get("game_id")
        if not isinstance(game_id, int) or isinstance(game_id, bool) or game_id <= 0:
            raise PurchaseImportValidationError(f"item {number}: game_id is required")
        try:
            amount = purchase_service._parse_amount(entry.get("paid_amount"))
            purchase_date = purchase_service._parse_date(entry.get("purchase_date"))
            purchase_type = purchase_service._clean_type(entry.get("purchase_type"))
            status = purchase_service._clean_status(entry.get("status"))
            notes = purchase_service._clean_notes(entry.get("notes"))
        except purchase_service.PurchaseValidationError as exc:
            raise PurchaseImportValidationError(
                f"item {number}: {exc.message}"
            ) from exc
        mark_complete = entry.get("mark_records_complete", False)
        if not isinstance(mark_complete, bool):
            raise PurchaseImportValidationError(
                f"item {number}: mark_records_complete must be a boolean"
            )
        rows.append(
            _CommitRow(
                game_id=game_id,
                purchase_date=purchase_date,
                paid_amount=amount,
                purchase_type=purchase_type,
                status=status,
                notes=notes,
                mark_records_complete=mark_complete,
            )
        )
    return rows


# 提交前再次校验所选记录，并在单个事务内写入。
def commit_import(items: Any) -> dict[str, int]:
    """Insert every row in one transaction; any failure rolls all of them back.

    The importer deliberately does not de-duplicate here: the preview marks
    suspicious rows and the user can still confirm a genuine second copy.
    """
    # Reject malformed selections before opening the write transaction.
    rows = _validate_commit_items(items)

    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            game_ids = sorted({row.game_id for row in rows})
            placeholders = ", ".join(["%s"] * len(game_ids))
            cur.execute(
                f"SELECT game_id FROM steam.games WHERE game_id IN ({placeholders})",
                tuple(game_ids),
            )
            found = {row[0] for row in cur.fetchall()}
            missing = [game_id for game_id in game_ids if game_id not in found]
            if missing:
                raise PurchaseImportValidationError(
                    f"game_id {missing[0]} does not exist"
                )

            complete_games: set[int] = set()
            paid_library_ids: set[int] = set()
            gift_library_ids: set[int] = set()
            for row in rows:
                library_id = purchase_service._ensure_library_entry(cur, row.game_id)
                cur.execute(
                    "INSERT INTO steam.purchases (library_id, purchase_date, "
                    "paid_amount, purchase_type, status, notes) "
                    "VALUES (%s, %s, %s, %s, %s, %s)",
                    (
                        library_id,
                        row.purchase_date,
                        row.paid_amount,
                        row.purchase_type,
                        row.status,
                        row.notes,
                    ),
                )
                if row.mark_records_complete:
                    cur.execute(
                        "UPDATE steam.library_entries SET purchase_records_complete = TRUE, "
                        "updated_at = now() WHERE library_id = %s",
                        (library_id,),
                    )
                    complete_games.add(row.game_id)
                inferred = purchase_service.infer_acquisition_from_purchase(
                    status=row.status,
                    paid_amount=row.paid_amount,
                    purchase_type=row.purchase_type,
                    notes=row.notes,
                    allow_gift_note=True,
                )
                if inferred == "paid":
                    paid_library_ids.add(library_id)
                elif inferred == "gift":
                    gift_library_ids.add(library_id)

            # A paid base/bundle row in the same batch takes precedence over a
            # zero-amount gift row for the same library entry.
            gift_library_ids -= paid_library_ids
            updated_paid = purchase_service.promote_unknown_acquisition(
                cur, sorted(paid_library_ids), "paid"
            )
            updated_gift = purchase_service.promote_unknown_acquisition(
                cur, sorted(gift_library_ids), "gift"
            )
    finally:
        conn.close()

    return {
        "imported_count": len(rows),
        "updated_complete_games": len(complete_games),
        "updated_acquisition_count": updated_paid + updated_gift,
        "updated_paid_count": updated_paid,
        "updated_gift_count": updated_gift,
    }

# 使用测试数据验证 purchase import 相关行为与边界条件。
"""Tests for the purchase-import parser, matching and preview logic.

All HTML/CSV/JSON samples under tests/fixtures/purchase_import are
SIMULATED and marked as such; they are not captured from a real account.

Parsing/matching tests need no database. ``commit_import`` is tested with
monkeypatched connections so the transaction path is exercised offline.
"""

from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal
from pathlib import Path

import pytest

from services import purchase_import_service as svc

FIXTURES = Path(__file__).parent / "fixtures" / "purchase_import"


def _read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


# --- money ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "amount", "currency", "negative"),
    [
        ("¥ 46.00", "46.00", "CNY", False),
        ("¥46.00", "46.00", "CNY", False),
        ("￥ 68", "68", "CNY", False),
        ("CNY 12.50", "12.50", "CNY", False),
        ("RMB 9.9", "9.9", "CNY", False),
        ("$9.99", "9.99", "USD", False),
        ("US$ 5.00", "5.00", "USD", False),
        ("HK$ 78.00", "78.00", "HKD", False),
        ("NT$ 300", "300", "TWD", False),
        ("JP¥ 1000", "1000", "JPY", False),
        ("€ 19,99", "19.99", "EUR", False),
        ("£12.50", "12.50", "GBP", False),
        ("-¥ 46.00", "46.00", "CNY", True),
        ("$-9.99", "9.99", "USD", True),
        ("1,234.00", "1234.00", "CNY", False),
        ("1.234,50", "1234.50", "CNY", False),
        # Currencies the importer can name but not convert are still named.
        ("₩ 12,000", "12000", "KRW", False),
        ("฿ 350.00", "350.00", "THB", False),
        ("CHF 12.50", "12.50", "CHF", False),
        ("zł 49,99", "49.99", "PLN", False),
        ("Rp 75.000", "75.000", "IDR", False),
        ("₹ 499", "499", "INR", False),
        ("R$ 19,90", "19.90", "BRL", False),
        # A currency the importer cannot identify must not be read as CNY.
        ("¤ 12.00", "12.00", "UNKNOWN", False),
    ],
)
def test_parse_money(text, amount, currency, negative):
    money = svc.parse_money(text)
    assert money.amount == Decimal(amount)
    assert money.currency == currency
    assert money.is_negative is negative


@pytest.mark.parametrize(
    "text", ["₩ 12,000", "฿ 350.00", "CHF 12.50", "zł 49,99", "Rp 75.000", "¤ 12.00"]
)
def test_parse_money_never_silently_books_unlisted_currency_as_cny(text):
    # The bug: an unlisted Steam regional currency fell through to CNY and
    # was stored as if it were yuan. Any explicit non-CNY marker must instead
    # surface as a currency the preview will not auto-import.
    assert svc.parse_money(text).currency != "CNY"


def test_parse_money_bare_number_and_cny_codes_are_still_cny():
    for text in ("46.00", "CNY 12.50", "RMB 9.9", "¥ 46.00", "￥ 68", "CN¥ 20"):
        assert svc.parse_money(text).currency == "CNY", text


def test_parse_money_rejects_text_without_digits():
    with pytest.raises(svc.PurchaseImportFormatError):
        svc.parse_money("free")


# --- dates ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2025-03-14", dt.date(2025, 3, 14)),
        ("2025/03/14", dt.date(2025, 3, 14)),
        ("2025年3月14日", dt.date(2025, 3, 14)),
        ("14 Jun, 2025", dt.date(2025, 6, 14)),
        ("Jun 14, 2025", dt.date(2025, 6, 14)),
        ("14 Jun 2025", dt.date(2025, 6, 14)),
    ],
)
def test_parse_date_variants(text, expected):
    assert svc.parse_date(text) == expected


@pytest.mark.parametrize("text", ["not a date", "2025-02-30", "31 Apr, 2025"])
def test_parse_date_rejects_invalid(text):
    assert svc.parse_date(text) is None


def test_parse_date_empty_is_none():
    assert svc.parse_date(None) is None
    assert svc.parse_date("  ") is None


# --- Steam HTML -------------------------------------------------------------


def test_english_history_parses_and_filters_non_games():
    result = svc.parse_steam_html(_read("steam_history_en.html"))
    assert result.detected_format == "steam_html"
    assert result.skipped_reasons == {"wallet_funding": 1, "community_market": 1}

    titles = [item.raw_title for item in result.items]
    assert titles == [
        "Hades",
        "The Witcher 3: Wild Hunt",
        "Red Dead Redemption 2",
        "Hades",
        "Hollow Knight: Silksong - Soundtrack",
        "Hades",
        "Orange Box Pack",  # multi-game order split, one row per game
        "Portal 2",
        "Mystery Game",
    ]
    assert result.row_count == 10

    hades = result.items[0]
    assert hades.purchase_date == dt.date(2025, 6, 8)
    assert hades.paid_amount == Decimal("46.00")
    assert hades.status == "paid"

    rdr = result.items[2]
    assert rdr.requires_cny_conversion is True
    assert rdr.paid_amount is None
    assert rdr.currency == "USD"
    assert rdr.raw_amount_text == "$9.99"
    assert "currency_conversion_required" in rdr.warnings

    soundtrack = result.items[4]
    assert soundtrack.purchase_type == "dlc"
    assert "dlc_suspected" in soundtrack.warnings

    refund = result.items[5]
    assert refund.status == "refunded"
    assert refund.paid_amount == Decimal("46.00")

    bundle = result.items[6]
    assert bundle.raw_title == "Orange Box Pack"
    assert bundle.item_names == ["Orange Box Pack"]
    assert bundle.is_bundle_hint is True
    assert bundle.purchase_type == "base"
    # Two games share ¥100.00 equally; the parts always sum to the order total.
    assert bundle.paid_amount == Decimal("50.00")
    assert bundle.order_title == "Orange Box Pack / Portal 2"
    assert "order_split" in bundle.warnings
    assert "amount_allocated" in bundle.warnings
    portal = result.items[7]
    assert portal.paid_amount == Decimal("50.00")
    assert portal.order_index == 1
    assert portal.order_title == "Orange Box Pack / Portal 2"
    assert portal.raw_amount_text == "¥ 100.00"


def test_chinese_history_parses_refund_and_wallet():
    result = svc.parse_steam_html(_read("steam_history_zh.html"))
    assert result.skipped_reasons == {"wallet_funding": 1, "community_market": 1}

    purchase, refund, jpy = result.items
    assert purchase.purchase_date == dt.date(2025, 3, 14)
    assert refund.status == "refunded"
    assert refund.paid_amount == Decimal("68.00")
    assert jpy.currency == "JPY"
    assert jpy.requires_cny_conversion is True
    assert jpy.paid_amount is None


def test_html_without_wallet_rows_is_rejected():
    with pytest.raises(svc.PurchaseImportFormatError):
        svc.parse_steam_html("<html><body><p>nothing</p></body></html>")


def test_html_nested_div_in_product_block_keeps_one_name():
    # A product div wrapping its title in a nested div must still read as a
    # single product, not split at the inner </div>.
    content = (
        '<html><body><table>'
        '<tr class="wallet_table_row">'
        '<td class="wht_date">7 Sep, 2025</td>'
        '<td class="wht_items"><div class="item"><div class="title">Hades</div></div></td>'
        '<td class="wht_type"><div>Purchase</div></td>'
        '<td class="wht_total">¥ 46.00</td>'
        '</tr></table></body></html>'
    )
    result = svc.parse_steam_html(content)
    assert [item.raw_title for item in result.items] == ["Hades"]
    assert result.items[0].paid_amount == Decimal("46.00")


def test_html_nested_payment_label_is_not_a_product():
    # A skip-flagged payment/refund label with a nested div must stay skipped
    # through its own closing tag and not leak its text as a product name.
    content = (
        '<html><body><table>'
        '<tr class="wallet_table_row">'
        '<td class="wht_date">7 Sep, 2025</td>'
        '<td class="wht_items"><div>Dota 2</div>'
        '<div class="wth_payment"><div>惊世奇珍</div></div></td>'
        '<td class="wht_type"><div>游戏内购买</div></td>'
        '<td class="wht_total">¥ 35.00</td>'
        '</tr></table></body></html>'
    )
    result = svc.parse_steam_html(content)
    assert [item.raw_title for item in result.items] == ["Dota 2"]


@pytest.mark.parametrize(
    ("total_text", "currency", "unknown"),
    [
        ("₩ 12,000", "KRW", False),
        ("฿ 350.00", "THB", False),
        ("CHF 12.50", "CHF", False),
        ("zł 49,99", "PLN", False),
        ("¤ 12.00", "UNKNOWN", True),
    ],
)
def test_html_unlisted_currency_requires_conversion_not_cny(
    total_text, currency, unknown
):
    content = (
        '<html><body><table>'
        '<tr class="wallet_table_row">'
        '<td class="wht_date">7 Sep, 2025</td>'
        '<td class="wht_items"><a href="/app/1/">Hades</a></td>'
        '<td class="wht_type"><div>Purchase</div></td>'
        f'<td class="wht_total">{total_text}</td>'
        '</tr></table></body></html>'
    )
    item = svc.parse_steam_html(content).items[0]
    # The amount is readable but not in CNY: it must wait for a manual
    # conversion rather than being booked as if it were yuan.
    assert item.currency == currency
    assert item.requires_cny_conversion is True
    assert item.paid_amount is None
    assert "currency_conversion_required" in item.warnings
    assert ("currency_unknown" in item.warnings) is unknown


# --- bundled and multi-game orders -----------------------------------------


def test_base_plus_dlc_row_becomes_one_bundle_record():
    result = svc.parse_steam_html(_read("steam_history_bundles.html"))
    witcher = result.items[0]
    assert witcher.raw_title == "The Witcher 3: Wild Hunt"
    assert witcher.purchase_type == "bundle"
    assert witcher.paid_amount == Decimal("128.00"), "a bundle keeps the order total"
    assert witcher.is_bundle_hint is True
    assert "bundle_pair" in witcher.warnings
    assert "The Witcher 3: Wild Hunt - Expansion Pass" in witcher.notes
    assert (
        witcher.order_title
        == "The Witcher 3: Wild Hunt / The Witcher 3: Wild Hunt - Expansion Pass"
    )


def test_bundle_detection_covers_link_and_text_forms():
    result = svc.parse_steam_html(_read("steam_history_bundles.html"))
    hades = result.items[1]
    assert hades.raw_title == "Hades"
    assert hades.purchase_type == "bundle"
    assert hades.paid_amount == Decimal("58.00")


def test_one_base_with_several_dlcs_is_one_bundle():
    result = svc.parse_steam_html(_read("steam_history_bundles.html"))
    elden = result.items[4]
    assert elden.raw_title == "ELDEN RING"
    assert elden.purchase_type == "bundle"
    assert elden.paid_amount == Decimal("298.00")
    assert "Season Pass" in elden.notes
    assert "Soundtrack" in elden.notes
    # The three products collapse into a single record.
    assert len([item for item in result.items if item.raw_title == "ELDEN RING"]) == 1


def test_bundle_owner_is_the_base_game_even_when_listed_last():
    content = (
        '<html><body><table>'
        '<tr class="wallet_table_row">'
        '<td class="wht_date">7 Sep, 2025</td>'
        '<td class="wht_items"><a href="/app/2/">Hades - Soundtrack</a>, '
        '<a href="/app/1/">Hades</a></td>'
        '<td class="wht_type"><div>Purchase</div></td>'
        '<td class="wht_total">¥ 58.00</td>'
        '</tr></table></body></html>'
    )
    result = svc.parse_steam_html(content)
    assert len(result.items) == 1
    assert result.items[0].raw_title == "Hades"
    assert result.items[0].purchase_type == "bundle"


def test_order_with_two_full_games_splits_the_total_equally():
    result = svc.parse_steam_html(_read("steam_history_bundles.html"))
    hollow, silksong = result.items[2], result.items[3]
    assert (hollow.raw_title, silksong.raw_title) == ("Hollow Knight", "Hollow Knight: Silksong")
    assert hollow.purchase_type == "base" and silksong.purchase_type == "base"
    assert hollow.paid_amount == silksong.paid_amount == Decimal("45.00")
    assert hollow.paid_amount + silksong.paid_amount == Decimal("90.00")
    assert hollow.raw_amount_text == silksong.raw_amount_text == "¥ 90.00"
    assert hollow.order_index == 0 and silksong.order_index == 1
    assert hollow.order_title == silksong.order_title == "Hollow Knight / Hollow Knight: Silksong"
    assert "order_split" in hollow.warnings and "order_split" in silksong.warnings


def test_split_total_remainder_goes_to_last_item():
    amounts = svc._split_amounts(Decimal("85.70"), 6)
    assert amounts == [Decimal("14.28")] * 5 + [Decimal("14.30")]
    assert sum(amounts) == Decimal("85.70")
    assert svc._split_amounts(None, 3) == [None, None, None]


def test_repeated_links_in_one_row_are_one_product():
    content = (
        '<html><body><table>'
        '<tr class="wallet_table_row">'
        '<td class="wht_date">1 Apr, 2025</td>'
        '<td class="wht_items"><a href="/app/1/">Hades</a>, <a href="/app/1/">Hades</a></td>'
        '<td class="wht_type"><div>Purchase</div></td>'
        '<td class="wht_total">¥ 46.00</td>'
        '</tr></table></body></html>'
    )
    result = svc.parse_steam_html(content)
    assert len(result.items) == 1
    assert result.items[0].paid_amount == Decimal("46.00")
    assert result.items[0].purchase_type == "base"


# --- live Steam history layout (products in plain divs, no links) ----------


def test_live_layout_splits_products_listed_as_divs():
    result = svc.parse_steam_html(_read("steam_history_live_layout.html"))
    assert result.row_count == 5
    order = [
        item.raw_title for item in result.items
        if item.order_title and "Hollow Knight" in item.order_title
    ]
    assert order == [
        "Hollow Knight", "挺进地牢", "Undertale", "Brotato",
        "Titanfall® 2: Ultimate Edition",
    ]
    for item in result.items:
        if item.row_index == 2:
            assert item.paid_amount == Decimal("13.48")
            assert item.raw_amount_text == "¥ 67.40"
    assert result.skipped_reasons["wallet_funding"] == 1


def test_live_layout_in_game_purchase_excludes_payment_note():
    result = svc.parse_steam_html(_read("steam_history_live_layout.html"))
    dota = result.items[0]
    assert dota.raw_title == "Dota 2", "an in-game item payment note is not a product"
    assert dota.paid_amount == Decimal("35.00")


def test_live_layout_refund_event_and_original_purchase():
    result = svc.parse_steam_html(_read("steam_history_live_layout.html"))
    monster = [item for item in result.items if item.raw_title == "Monster Hunter: World"]
    statuses = sorted(item.status for item in monster)
    # The refund row is a separate transaction; the struck-through original
    # purchase stays a paid record so net spend remains auditable.
    assert statuses == ["paid", "refunded"]
    assert all(item.paid_amount == Decimal("48.84") for item in monster)


def test_live_layout_notes_have_no_tab_separators():
    result = svc.parse_steam_html(_read("steam_history_live_layout.html"))
    for item in result.items:
        assert "\t" not in (item.notes or ""), item.notes


# --- pasted text ------------------------------------------------------------


def test_pasted_text_with_header():
    content = (
        "Date\tItems\tType\tTotal\n"
        "8 Jun, 2025\tHades\tPurchase\t¥ 46.00\n"
        "1 Jan, 2025\tWallet Credit\tWallet Credit\t¥ 100.00\n"
    )
    result = svc.parse_pasted_text(content)
    assert result.detected_format == "text"
    assert len(result.items) == 1
    assert result.items[0].raw_title == "Hades"
    assert result.skipped_reasons["wallet_funding"] == 1


def test_pasted_text_without_header_uses_column_order():
    content = "8 Jun, 2025\tHades\tPurchase\t¥ 46.00\n"
    result = svc.parse_pasted_text(content)
    assert result.items[0].raw_title == "Hades"


def test_pasted_text_requires_tabs():
    with pytest.raises(svc.PurchaseImportFormatError):
        svc.parse_pasted_text("Date,Items,Type,Total\n8 Jun 2025,Hades,Purchase,1\n")


def test_pasted_text_joins_multiline_cells_from_steam_copy():
    # Copying the live table puts each product of a multi-product order on
    # its own line inside one cell, while the tab separators still follow
    # the row. This used to fail with "expected 4 columns".
    content = (
        "Date\tItems\tType\tTotal\n"
        "2025 年 3 月 14 日\tHollow Knight\n"
        "挺进地牢\n"
        "Undertale\t购买\t¥ 67.40\n"
        "2025 年 3 月 20 日\tHades\t购买\t¥ 68.00\n"
    )
    result = svc.parse_pasted_text(content)
    titles = [item.raw_title for item in result.items]
    assert titles == ["Hollow Knight", "挺进地牢", "Undertale", "Hades"]
    order = [item for item in result.items if item.row_index == 1]
    assert all(item.order_title == "Hollow Knight / 挺进地牢 / Undertale" for item in order)


def test_pasted_text_multiline_order_total_uses_last_column():
    # Live copy carries a base-price cell before the total, and wrapped
    # product lines must not shift the total column.
    content = (
        "2025 年 3 月 14 日\tHollow Knight\n"
        "挺进地牢\t购买\t¥ 67.40\t¥ 67.40\n"
    )
    result = svc.parse_pasted_text(content)
    assert [item.raw_title for item in result.items] == ["Hollow Knight", "挺进地牢"]
    assert result.items[0].paid_amount == Decimal("33.70")
    assert result.items[1].paid_amount == Decimal("33.70")


def test_pasted_text_rejects_row_with_too_few_columns():
    with pytest.raises(svc.PurchaseImportFormatError):
        svc.parse_pasted_text("8 Jun, 2025\tHades\n")


# --- CSV template -----------------------------------------------------------


def test_csv_template_has_bom_and_header():
    raw = svc.csv_template_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    assert text.splitlines()[0].startswith("steam_appid,game_name,purchase_date")


def test_csv_parse_with_chinese_aliases():
    content = (
        "# comments and blank lines are ignored\n"
        "\n"
        "游戏名称,购买日期,实付金额,币种,类型,状态,备注\n"
        "Hades,2025-03-14,68.00,,base,paid,\n"
        "The Witcher 3,2025/03/15,99.00,CNY,dlc,refunded,spring sale\n"
    )
    result = svc.parse_csv(content)
    assert result.detected_format == "csv"
    assert [i.raw_title for i in result.items] == ["Hades", "The Witcher 3"]
    first, second = result.items
    assert first.paid_amount == Decimal("68.00")
    assert first.currency == "CNY"
    assert second.purchase_type == "dlc"
    assert second.status == "refunded"
    assert second.notes == "spring sale"


def test_csv_foreign_currency_requires_conversion():
    content = "game_name,paid_amount,currency\nHades,9.99,USD\n"
    item = svc.parse_csv(content).items[0]
    assert item.paid_amount is None
    assert item.requires_cny_conversion is True
    assert item.currency == "USD"


def test_csv_rows_default_to_records_complete():
    # An omitted column or blank cell pre-checks completeness; the user can
    # still clear it in the preview before committing.
    content = "game_name,paid_amount\nHades,46.00\n"
    assert svc.parse_csv(content).items[0].mark_records_complete is True
    blank = "game_name,paid_amount,mark_records_complete\nHades,46.00,\n"
    assert svc.parse_csv(blank).items[0].mark_records_complete is True


def test_csv_explicit_false_keeps_records_incomplete():
    content = "game_name,paid_amount,mark_records_complete\nHades,46.00,false\n"
    assert svc.parse_csv(content).items[0].mark_records_complete is False


@pytest.mark.parametrize(
    ("content", "message_part"),
    [
        ("game_name,paid_amount\n,10\n", "game_name or steam_appid"),
        ("game_name\nHades\n", "paid_amount"),
        ("game_name,paid_amount\nHades,-5\n", "cannot be negative"),
        ("game_name,paid_amount,purchase_date\nHades,10,2025-02-30\n", "invalid purchase_date"),
        ("game_name,paid_amount,purchase_type\nHades,10,addon\n", "purchase_type"),
        ("game_name,paid_amount,status\nHades,10,pending\n", "status"),
        ("game_name,paid_amount,currency\nHades,10,USDX\n", "invalid currency"),
        ("game_name,paid_amount\nHades,1.234\n", "at most 2 decimals"),
    ],
)
def test_csv_validation_errors(content, message_part):
    with pytest.raises(svc.PurchaseImportFormatError) as excinfo:
        svc.parse_csv(content)
    assert message_part in excinfo.value.message


# --- JSON template ----------------------------------------------------------


def test_json_template_is_valid():
    payload = json.loads(svc.json_template())
    assert payload["items"] == []
    assert set(payload["_fields"]) >= {
        "game_name", "paid_amount", "purchase_type", "status"
    }


def test_json_template_shape_parses():
    result = svc.parse_json(svc.json_template())
    assert result.detected_format == "json"
    assert result.items == []
    with pytest.raises(svc.PurchaseImportFormatError):
        svc.parse_json('{"items": [{"paid_amount": "1.00"}]}')


def test_json_template_rows_parse():
    payload = {
        "items": [
            {"game_name": "Hades", "paid_amount": "46.00", "purchase_date": "2025-03-14"},
            {"steam_appid": 1145360, "paid_amount": "9.99", "currency": "USD"},
        ]
    }
    result = svc.parse_json(json.dumps(payload))
    assert result.items[0].steam_appid is None
    assert result.items[1].steam_appid == 1145360
    assert result.items[1].requires_cny_conversion is True


def test_json_rows_default_to_records_complete():
    payload = {"items": [{"game_name": "Hades", "paid_amount": "46.00"}]}
    assert svc.parse_json(json.dumps(payload)).items[0].mark_records_complete is True
    opted_out = {
        "items": [
            {"game_name": "Hades", "paid_amount": "46.00", "mark_records_complete": False}
        ]
    }
    assert svc.parse_json(json.dumps(opted_out)).items[0].mark_records_complete is False


def test_json_accepts_console_export_shape():
    payload = {
        "items": [
            {"date": "8 Jun, 2025", "items": ["Hades"], "type": "Purchase", "total": "¥ 46.00"},
            {"date": "1 Jan, 2025", "items": "Wallet Credit", "type": "Wallet Credit", "total": "¥ 100.00"},
        ]
    }
    result = svc.parse_json(json.dumps(payload))
    assert result.detected_format == "json"
    assert len(result.items) == 1
    assert result.items[0].raw_title == "Hades"
    assert result.skipped_reasons["wallet_funding"] == 1


def test_json_rejects_invalid_documents():
    for content in ("not json", "42", '{"items": {}}'):
        with pytest.raises(svc.PurchaseImportFormatError):
            svc.parse_json(content)


# --- detection --------------------------------------------------------------


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ('{"items": []}', "json"),
        ("[]", "json"),
        ("<html><table class=\"wallet_table_row\"></table></html>", "steam_html"),
        ("Date\tItems\tType\tTotal\n", "text"),
        ("game_name,paid_amount\nHades,10\n", "csv"),
    ],
)
def test_detect_format(content, expected):
    assert svc.detect_format(content) == expected


def test_parse_import_rejects_empty_and_unknown_hint():
    with pytest.raises(svc.PurchaseImportFormatError):
        svc.parse_import("   ")
    with pytest.raises(svc.PurchaseImportValidationError):
        svc.parse_import("game_name,paid_amount\nHades,10\n", source_hint="pdf")


def test_parse_import_rejects_oversized_content():
    with pytest.raises(svc.PurchaseImportFormatError):
        svc.parse_import("a" * (svc.MAX_CONTENT_BYTES + 1))


def test_decode_content_requires_utf8():
    assert svc.decode_content(b"Hades") == "Hades"
    with pytest.raises(svc.PurchaseImportFormatError):
        svc.decode_content(b"\xff\xfe\x00H")


# --- name normalisation and matching ---------------------------------------


def test_normalize_name_folds_trademarks_and_separators():
    assert svc.normalize_name("The Witcher® 3: Wild Hunt – GOTY™") == "the witcher 3 wild hunt goty"


def test_game_index_matches_case_and_punctuation():
    games = [
        svc.GameOption(1, "Hades", 1145360, "steam", False, False),
        svc.GameOption(2, "The Witcher 3: Wild Hunt", 292030, "steam", False, False),
        svc.GameOption(3, "Hades II", None, "manual", False, False),
    ]
    index = svc._GameIndex(games)

    item = svc.ParsedItem(row_index=1, raw_title="HADES", item_names=["HADES"])
    game_id, name, status, candidates = index.match(item)
    assert (game_id, name, status) == (1, "Hades", "matched")
    assert candidates == [1]

    item = svc.ParsedItem(
        row_index=2, raw_title="The Witcher 3 - Wild Hunt", item_names=["The Witcher 3 - Wild Hunt"]
    )
    assert index.match(item)[:3] == (2, "The Witcher 3: Wild Hunt", "matched")


def test_game_index_prefers_appid_and_reports_ambiguity():
    games = [
        svc.GameOption(1, "Hades", 1145360, "steam", False, False),
        svc.GameOption(2, "Hades", None, "manual", False, False),
        svc.GameOption(3, "Hades", 999, "steam", False, False),
    ]
    index = svc._GameIndex(games)

    by_appid = svc.ParsedItem(row_index=1, raw_title="Hades", steam_appid=1145360)
    assert index.match(by_appid)[:3] == (1, "Hades", "matched")

    by_name = svc.ParsedItem(row_index=2, raw_title="Hades", item_names=["Hades"])
    game_id, _name, status, candidates = index.match(by_name)
    assert game_id is None and status == "ambiguous"
    assert candidates == [1, 2, 3]


def test_game_index_unmatched_and_bundle_multi_item():
    games = [svc.GameOption(7, "Portal 2", 620, "steam", False, False)]
    index = svc._GameIndex(games)

    bundle = svc.ParsedItem(
        row_index=1, raw_title="Orange Box Pack / Portal 2", item_names=["Orange Box Pack", "Portal 2"]
    )
    assert index.match(bundle)[:3] == (7, "Portal 2", "matched")

    unknown = svc.ParsedItem(row_index=2, raw_title="Nope", item_names=["Nope"])
    assert index.match(unknown)[:3] == (None, None, "unmatched")


# --- preview: duplicates and selection ------------------------------------


GAMES = [
    svc.GameOption(1, "Hades", 1145360, "steam", False, False),
    svc.GameOption(2, "The Witcher 3: Wild Hunt", 292030, "steam", False, True),
    svc.GameOption(3, "Red Dead Redemption 2", 1174180, "steam", False, False),
]


def _preview(content: str, *, existing=(), games=None):
    return svc.build_preview(
        content,
        games=list(GAMES if games is None else games),
        existing_fingerprints=list(existing),
    )


def test_preview_marks_batch_duplicates_unselected():
    preview = _preview(_read("steam_history_en.html"))
    by_title = {}
    for row in preview["items"]:
        by_title.setdefault(row["raw_title"], []).append(row)

    first, second = by_title["Hades"][:2]
    assert first["selected"] is True
    assert second["is_duplicate"] is True
    assert second["duplicate_source"] == "batch"
    assert second["selected"] is False

    summary = preview["summary"]
    assert summary["duplicate_count"] == 1
    # Soundtrack, both halves of the split order and Mystery Game are not
    # library titles.
    assert summary["unmatched_count"] == 4
    # Nine products from eight game rows, plus the two skipped non-game rows.
    assert summary["total_parsed"] == 11
    assert summary["source_rows"] == 10
    assert summary["foreign_currency_count"] == 1  # $9.99
    assert summary["skipped_non_game_count"] == 2
    assert preview["skipped_reasons"] == {"wallet_funding": 1, "community_market": 1}


def test_preview_marks_database_duplicates_unselected():
    existing = [(1, "2025-06-08", "46.00", "base", "paid")]
    preview = _preview(_read("steam_history_en.html"), existing=existing)
    paid_hades = [
        row for row in preview["items"]
        if row["raw_title"] == "Hades" and row["status"] == "paid"
    ]
    assert len(paid_hades) == 2
    assert all(row["is_duplicate"] for row in paid_hades)
    assert {row["duplicate_source"] for row in paid_hades} == {"database"}
    assert [row["selected"] for row in paid_hades] == [False, False]
    # The refund on a different date is not a duplicate of the paid record.
    refund = next(row for row in preview["items"] if row["status"] == "refunded")
    assert refund["is_duplicate"] is False


def test_preview_foreign_currency_row_not_selected():
    preview = _preview(_read("steam_history_en.html"))
    rdr = next(row for row in preview["items"] if row["raw_title"] == "Red Dead Redemption 2")
    assert rdr["requires_cny_conversion"] is True
    assert rdr["paid_amount"] is None
    assert rdr["selected"] is False


def test_preview_unmatched_row_not_selected_and_games_listed():
    preview = _preview(_read("steam_history_en.html"))
    mystery = next(row for row in preview["items"] if row["raw_title"] == "Mystery Game")
    assert mystery["match_status"] == "unmatched"
    assert mystery["selected"] is False
    assert {game["game_id"] for game in preview["games"]} == {1, 2, 3}


def test_preview_refund_row_is_selected_and_fingerprinted():
    preview = _preview(_read("steam_history_en.html"))
    refund = next(row for row in preview["items"] if row["status"] == "refunded")
    assert refund["paid_amount"] == "46.00"
    assert refund["selected"] is True


def test_preview_existing_fingerprints_returned():
    existing = [(1, "2025-06-08", "46.00", "base", "paid")]
    preview = _preview("game_name,paid_amount\nHades,10\n", existing=existing)
    assert preview["existing_fingerprints"] == [[1, "2025-06-08", "46.00", "base", "paid"]]


# --- preview: split orders and bundles -------------------------------------


SPLIT_GAMES = GAMES + [
    svc.GameOption(4, "Hollow Knight", 1030300, "steam", False, False),
    svc.GameOption(5, "Hollow Knight: Silksong", 1030301, "steam", False, False),
]


def test_preview_splits_order_and_binds_one_game_per_row():
    preview = _preview(_read("steam_history_bundles.html"), games=SPLIT_GAMES)
    order_rows = [
        row for row in preview["items"]
        if row["order_title"] == "Hollow Knight / Hollow Knight: Silksong"
    ]
    assert [row["raw_title"] for row in order_rows] == ["Hollow Knight", "Hollow Knight: Silksong"]
    # Each row of a multi-game order is pre-filled with its equal share of
    # the order total, so it is importable unless it is flagged as a duplicate.
    assert [row["matched_game_id"] for row in order_rows] == [4, 5]
    assert [row["paid_amount"] for row in order_rows] == ["45.00", "45.00"]
    assert all("order_split" in row["warnings"] for row in order_rows)


def test_preview_split_rows_may_bind_the_same_game():
    games = GAMES + [svc.GameOption(4, "Hollow Knight", 1030300, "steam", False, False)]
    preview = _preview(_read("steam_history_bundles.html"), games=games)
    silksong = next(
        row for row in preview["items"] if row["raw_title"] == "Hollow Knight: Silksong"
    )
    # The parser never guesses which game a product name belongs to; a name
    # that does not match stays unbound for the user to resolve.
    assert silksong["match_status"] == "unmatched"
    assert silksong["paid_amount"] == "45.00"
    assert silksong["selected"] is False


def test_preview_bundle_row_matches_base_game_and_is_selected():
    preview = _preview(_read("steam_history_bundles.html"), games=SPLIT_GAMES)
    witcher = next(
        row for row in preview["items"] if row["raw_title"] == "The Witcher 3: Wild Hunt"
    )
    assert witcher["purchase_type"] == "bundle"
    assert witcher["matched_game_id"] == 2
    assert witcher["paid_amount"] == "128.00"
    assert witcher["is_bundle_hint"] is True
    assert witcher["selected"] is True, "a bundle is a single complete record"


# --- commit validation (offline) ------------------------------------------


def test_commit_rejects_bad_payloads_before_connecting():
    for payload in ([], None, [{"paid_amount": "1"}], [{"game_id": 1, "paid_amount": "-1"}]):
        with pytest.raises(svc.PurchaseImportValidationError):
            svc.commit_import(payload)


class _FakeCursor:
    def __init__(self, existing_ids):
        self.existing_ids = existing_ids
        self.executed: list[tuple[str, tuple]] = []
        self._result = None
        self.rowcount = 0

    def execute(self, sql, params=()):
        self.executed.append((sql, params))
        if sql.startswith("SELECT game_id FROM steam.games WHERE game_id IN"):
            self._result = [(game_id,) for game_id in self.existing_ids]
        elif "SELECT library_id FROM steam.library_entries" in sql:
            self._result = [(params[0] * 10,)]
        elif "RETURNING" in sql:
            self._result = [(1,)]
        else:
            self._result = None
        self.rowcount = 1

    def fetchall(self):
        return self._result or []

    def fetchone(self):
        return self._result[0] if self._result else None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor
        self.committed = False
        self.closed = False

    def cursor(self):
        return self._cursor

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            self.committed = True
        return False

    def close(self):
        self.closed = True


def _patch_connection(monkeypatch, existing_ids):
    cursor = _FakeCursor(existing_ids)
    connection = _FakeConnection(cursor)
    monkeypatch.setattr(svc, "get_connection", lambda: connection)
    return cursor, connection


def test_commit_import_inserts_and_marks_complete(monkeypatch):
    cursor, connection = _patch_connection(monkeypatch, existing_ids=[1])

    result = svc.commit_import(
        [
            {
                "game_id": 1,
                "paid_amount": "46.00",
                "purchase_date": "2025-06-08",
                "mark_records_complete": True,
            },
            {"game_id": 1, "paid_amount": "10.00", "status": "refunded"},
        ]
    )

    assert result == {
        "imported_count": 2,
        "updated_complete_games": 1,
        "updated_acquisition_count": 1,
        "updated_paid_count": 1,
        "updated_gift_count": 0,
    }
    assert connection.committed is True and connection.closed is True
    inserts = [sql for sql, _ in cursor.executed if "INSERT INTO steam.purchases" in sql]
    assert len(inserts) == 2
    updates = [params for sql, params in cursor.executed if "purchase_records_complete = TRUE" in sql]
    assert updates == [(10,)]
    acq_updates = [
        params for sql, params in cursor.executed if "SET acquisition_type = %s" in sql
    ]
    assert acq_updates == [("paid", 10)]


def test_commit_import_promotes_paid_and_zero_gift_with_paid_precedence(monkeypatch):
    cursor, _connection = _patch_connection(monkeypatch, existing_ids=[1, 2, 3])
    result = svc.commit_import(
        [
            {"game_id": 1, "paid_amount": "0.00", "notes": "Gift · gift"},
            {"game_id": 2, "paid_amount": "0.00", "notes": "gift"},
            {"game_id": 2, "paid_amount": "36.00", "purchase_type": "bundle"},
            {"game_id": 3, "paid_amount": "12.00", "purchase_type": "dlc"},
        ]
    )
    assert result == {
        "imported_count": 4,
        "updated_complete_games": 0,
        "updated_acquisition_count": 2,
        "updated_paid_count": 1,
        "updated_gift_count": 1,
    }
    acq_updates = [
        params for sql, params in cursor.executed if "SET acquisition_type = %s" in sql
    ]
    # game 2 (library 20) had both paid bundle and 0-gift, so only paid runs for 20;
    # game 1 (library 10) becomes gift; game 3 (dlc) is skipped.
    assert acq_updates == [("paid", 20), ("gift", 10)]


def test_commit_import_rejects_missing_game(monkeypatch):
    _patch_connection(monkeypatch, existing_ids=[1])
    with pytest.raises(svc.PurchaseImportValidationError) as excinfo:
        svc.commit_import([{"game_id": 2, "paid_amount": "10.00"}])
    assert "does not exist" in excinfo.value.message


def test_commit_import_rolls_back_on_insert_error(monkeypatch):
    cursor, connection = _patch_connection(monkeypatch, existing_ids=[1])

    original_execute = cursor.execute

    def failing_execute(sql, params=()):
        if "INSERT INTO steam.purchases" in sql:
            raise RuntimeError("db exploded")
        return original_execute(sql, params)

    cursor.execute = failing_execute

    with pytest.raises(RuntimeError):
        svc.commit_import([{"game_id": 1, "paid_amount": "10.00"}])
    assert connection.committed is False
    assert connection.closed is True

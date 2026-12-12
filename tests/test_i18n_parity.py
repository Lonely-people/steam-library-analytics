# 使用测试数据验证 i18n parity 相关行为与边界条件。
"""S8 comprehensive tests.

Two layers:

* Static checks that need no database: the bilingual dictionary is
  symmetric, every key used by templates exists, and no template carries
  untranslated user-visible text.
* Live checks against the real database: all four pages render, the API
  contract holds, and the parity the report relies on is verified end to
  end.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
I18N = ROOT / "static" / "js" / "i18n.js"
TEMPLATES = sorted((ROOT / "templates").glob("*.html"))
JS_FILES = sorted((ROOT / "static" / "js").glob("*.js"))


@pytest.fixture()
def client():
    """Flask test client bound to the real database (pages query it on load)."""
    from app import create_app

    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()


def _language_block(source: str, lang: str) -> str:
    start = source.index(f'"{lang}"')
    i = source.index("{", start)
    depth = 0
    for j in range(i, len(source)):
        if source[j] == "{":
            depth += 1
        elif source[j] == "}":
            depth -= 1
            if depth == 0:
                return source[i + 1:j]
    raise AssertionError(f"unbalanced language block for {lang}")


@pytest.fixture(scope="module")
def dictionaries():
    source = I18N.read_text(encoding="utf-8")
    zh = re.findall(r'"([a-zA-Z0-9_.]+)"\s*:', _language_block(source, "zh-CN"))
    en = re.findall(r'"([a-zA-Z0-9_.]+)"\s*:', _language_block(source, "en"))
    return set(zh), set(en), zh, en


def test_dictionary_keys_are_symmetric(dictionaries):
    zh, en, _zh_list, _en_list = dictionaries
    assert not (zh - en), f"missing in en: {sorted(zh - en)}"
    assert not (en - zh), f"missing in zh: {sorted(en - zh)}"


def test_no_duplicate_keys(dictionaries):
    _zh, _en, zh_list, en_list = dictionaries
    assert len(zh_list) == len(set(zh_list))
    assert len(en_list) == len(set(en_list))


def test_no_empty_translations():
    source = I18N.read_text(encoding="utf-8")
    for lang in ("zh-CN", "en"):
        assert not re.findall(r'"[a-zA-Z0-9_.]+"\s*:\s*""', _language_block(source, lang)), lang


def test_every_template_key_exists(dictionaries):
    zh, en, _z, _e = dictionaries
    used = set()
    for path in TEMPLATES:
        text = path.read_text(encoding="utf-8")
        used |= set(re.findall(r'data-i18n(?:-placeholder|-title)?="([a-zA-Z0-9_.]+)"', text))
    assert used, "no data-i18n attributes found"
    assert not (used - zh), f"template keys missing: {sorted(used - zh)}"
    assert not (used - en)


def test_templates_have_no_untranslated_text_nodes():
    """Any visible text between tags must sit on an element with data-i18n."""
    offenders = []
    for path in TEMPLATES:
        for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith(("{#", "<!--")):
                continue
            for match in re.finditer(r">([^<>{}]+)<", line):
                text = match.group(1).strip()
                if not text or "data-i18n" in line:
                    continue
                # Currency symbols and punctuation are locale-neutral.
                if re.fullmatch(r"[¥—·:/\-\s\d.%‹›]+", text):
                    continue
                offenders.append(f"{path.name}:{line_no}: {text!r}")
    assert not offenders, "untranslated text:\n" + "\n".join(offenders)


def test_nav_covers_all_four_pages():
    base = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")
    for key in ("nav.library", "nav.dashboard", "nav.purchases", "nav.analytics"):
        assert f'data-i18n="{key}"' in base
    # No page should still be disabled now that every page exists.
    assert 'nav-link disabled' not in base


def test_all_four_pages_render(client):
    for path in ("/library", "/dashboard", "/purchases", "/analytics"):
        response = client.get(path)
        assert response.status_code == 200, path
        body = response.get_data(as_text=True)
        assert 'js/i18n.js' in body
        assert 'id="lang-toggle"' in body


def test_language_switch_persists():
    """The dictionary reads localStorage first; guard the storage key name."""
    source = I18N.read_text(encoding="utf-8")
    assert 'steam_library_lang' in source
    assert "localStorage.getItem" in source
    assert "localStorage.setItem" in source


def test_api_contract_shapes(client):
    overview = client.get("/api/stats/overview").get_json()
    for field in ("total_games", "total_minutes", "known_spend", "unstarted_rate"):
        assert field in overview, field
    assert "uncompleted_rate" not in overview
    assert "status_unknown_count" not in overview

    genres = client.get("/api/stats/genres").get_json()
    assert "items" in genres

    costs = client.get("/api/stats/costs").get_json()
    for key in ("ranked", "idle", "zero_cost", "idle_total"):
        assert key in costs, key

    yearly = client.get("/api/stats/yearly").get_json()
    assert "items" in yearly and "undated_records" in yearly


def test_pages_do_not_leak_credentials(client):
    """No page or API response should carry the configured passwords or keys."""
    import config

    secrets = [
        s
        for s in (
            config.Config.DB_PASSWORD,
            config.Config.STEAM_API_KEY,
            client.application.secret_key,
        )
        if s and s != "REPLACE_ME"
    ]
    for path in ("/library", "/dashboard", "/purchases", "/analytics",
                 "/api/auth/me",
                 "/api/stats/overview", "/api/games", "/api/purchases"):
        body = client.get(path).get_data(as_text=True)
        for secret in secrets:
            assert secret not in body, f"secret leaked into {path}"


def test_login_and_enrich_ui_wired():
    """The guest/login/enrich affordances must exist and use i18n keys."""
    base = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")
    assert "/auth/steam/login" in base
    assert 'data-i18n="auth.login"' in base
    assert 'data-i18n="auth.logout"' in base

    library = (ROOT / "templates" / "library.html").read_text(encoding="utf-8")
    for key in (
        "guest.title",
        "guest.body",
        "library.enrich",
        "library.achievements",
        "col.genres",
        "col.achievements",
    ):
        assert f'data-i18n="{key}"' in library, key
    for removed in ("filter-completion", "field-completion", "field-progress"):
        assert removed not in library

    purchases = (ROOT / "templates" / "purchases.html").read_text(encoding="utf-8")
    assert "store.steampowered.com/account/history" in purchases

    script = (ROOT / "static" / "js" / "library.js").read_text(encoding="utf-8")
    assert "/api/steam/enrich" in script
    assert "/api/steam/achievements" in script
    assert "steam:auth" in script
    assert "completion_status" not in script
    assert "progress_percent" not in script

    dashboard = (ROOT / "static" / "js" / "dashboard.js").read_text(encoding="utf-8")
    assert "uncompleted_rate" not in dashboard
    assert "status_unknown" not in dashboard

    # Notice consumption and sign-out are shared across pages in account.js.
    account = (ROOT / "static" / "js" / "account.js").read_text(encoding="utf-8")
    assert "/auth/logout" in account
    assert "steam-logout" in account
    assert "/api/auth/me" in account
    assert "login-notice" in account
    assert "configured_fallback" in account
    assert "showPrivacyHelpAlert" in account

    assert "library-privacy-notice" in library
    assert "showPrivacyHelpAlert" in script

    common = (ROOT / "static" / "js" / "common.js").read_text(encoding="utf-8")
    assert "showPrivacyHelpAlert" in common
    assert "steamcommunity.com/my/edit/settings" in common


def test_privacy_help_keys_exist(dictionaries):
    zh, en, _z, _e = dictionaries
    for key in (
        "login.error_privacy",
        "privacy.help_title",
        "privacy.step_profile",
        "privacy.step_wait",
        "privacy.step_account",
        "privacy.step_key",
        "privacy.open_steam_settings",
        "privacy.retry_hint",
    ):
        assert key in zh, key
        assert key in en, key


def test_account_script_loaded_on_every_page(client):
    """Sign-out lives in the shared navbar, so every page must load it."""
    for path in ("/library", "/dashboard", "/purchases", "/analytics"):
        body = client.get(path).get_data(as_text=True)
        assert "js/account.js" in body, path


@pytest.mark.parametrize("path, login_count", [
    ("/library", 2), ("/dashboard", 1), ("/purchases", 1), ("/analytics", 1),
])
def test_shared_library_warning_describes_every_steam_login(client, path, login_count):
    response = client.get(path)
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert body.count('id="steam-shared-library-note"') == 1
    assert 'data-i18n="auth.shared_library_note"' in body
    login_links = re.findall(r'<a\b[^>]*href="/auth/steam/login"[^>]*>', body)
    assert len(login_links) == login_count
    for link in login_links:
        assert 'aria-describedby="steam-shared-library-note"' in link


@pytest.mark.parametrize("path", ["/library", "/dashboard", "/purchases", "/analytics"])
def test_theme_and_shared_chrome_wired(client, path):
    response = client.get(path)
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "js/theme.js" in body
    assert "js/common.js" in body
    assert "img/logo.svg" in body
    assert 'id="theme-toggle"' in body
    assert 'id="confirm-modal"' in body
    assert f'nav-link active"\n                       aria-current="page"\n                       href="{path}"' in body


def test_ui_polish_controls_wired(client):
    library = client.get("/library").get_data(as_text=True)
    for id_attr in (
        "filter-genre",
        "filter-sort",
        "page-size",
        "first-page",
        "last-page",
        "achievements-close",
        "enrich-close",
    ):
        assert f'id="{id_attr}"' in library, id_attr

    dashboard = client.get("/dashboard").get_data(as_text=True)
    assert "dash.quick_actions" in dashboard
    assert "dash.sync_history" in dashboard

    purchases = client.get("/purchases").get_data(as_text=True)
    for id_attr in ("game-filter-input", "purchases-summary", "import-pill-1", "import-source-bar"):
        assert f'id="{id_attr}"' in purchases, id_attr

    analytics = client.get("/analytics").get_data(as_text=True)
    for id_attr in ("cost-limit", "idle-limit", "zero-cost-toggle"):
        assert f'id="{id_attr}"' in analytics, id_attr

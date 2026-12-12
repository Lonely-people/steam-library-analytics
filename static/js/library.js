// 管理游戏库筛选、编辑、批量设置和 Steam 同步交互。
/* Library page behaviour: fetch, filter, sort, create, edit, hide, delete. */
(function () {
  "use strict";

  var GUEST_DISMISS_KEY = "steam_library_guest_dismissed";
  var ACQUISITION_VALUES = ["unknown", "paid", "free_to_play", "free_claimed", "gift"];
  var FREE_ACQUISITION_VALUES = { free_to_play: true, free_claimed: true, gift: true };
  var state = {
    limit: 20,
    offset: 0,
    total: 0,
    filters: {},
    genres: [],
    items: [],
    selected: {},
    freeUnknownOnly: false,
    freeCandidates: 0,
    freeBannerDismissed: false
  };
  var editingId = null;
  var skippedGames = [];

  function t(key, vars) {
    return window.i18n.t(key, vars);
  }

  function qs(id) {
    return document.getElementById(id);
  }

  function currentLang() {
    return window.i18n.getLang();
  }

  function toast(message, isError) {
    window.uiCommon.toast(message, isError);
  }

  function request(url, options) {
    return window.uiCommon.request(url, options);
  }

  function readFilters() {
    state.filters = {
      search: qs("filter-search").value.trim(),
      source: qs("filter-source").value,
      acquisition_type: qs("filter-acquisition").value,
      genre_id: qs("filter-genre").value,
      free_unknown_only: state.freeUnknownOnly ? "true" : "",
      sort: qs("filter-sort").value || "name_asc",
      include_hidden: qs("filter-hidden").checked ? "true" : ""
    };
  }

  function buildQuery() {
    var params = new URLSearchParams();
    Object.keys(state.filters).forEach(function (key) {
      if (state.filters[key] !== "" && state.filters[key] !== null && state.filters[key] !== undefined) {
        params.set(key, state.filters[key]);
      }
    });
    params.set("limit", String(state.limit));
    params.set("offset", String(state.offset));
    return params.toString();
  }

  function minutesLabel(minutes) {
    if (minutes < 60) {
      return minutes + " " + t("unit.minutes");
    }
    return (minutes / 60).toFixed(1) + " " + t("unit.hours");
  }

  function makeFallbackThumb(game) {
    var div = document.createElement("div");
    var ch = (game.game_name || "?").trim().charAt(0).toUpperCase() || "?";
    var tone = Math.abs(Number(game.game_id || 0)) % 6;
    div.className = "game-thumb-fallback thumb-tone-" + tone;
    div.textContent = ch;
    return div;
  }

  function renderThumb(game) {
    var wrap = document.createElement("div");
    wrap.className = "game-thumb-wrap";
    if (!game.image_url) {
      wrap.appendChild(makeFallbackThumb(game));
      return wrap;
    }
    var img = document.createElement("img");
    img.className = "game-thumb";
    img.alt = "";
    img.loading = "lazy";
    img.setAttribute("referrerpolicy", "no-referrer");
    img.src = game.image_url;
    img.addEventListener("error", function () {
      wrap.textContent = "";
      wrap.appendChild(makeFallbackThumb(game));
    });
    wrap.appendChild(img);
    return wrap;
  }

  // 区分未同步、无成就和已同步的成就进度。
  function renderAchievementCell(game) {
    var td = document.createElement("td");
    if (
      game.source === "manual" ||
      game.achievements_total === null ||
      game.achievements_total === undefined
    ) {
      var dash = document.createElement("span");
      dash.className = "text-muted";
      dash.textContent = "—";
      td.appendChild(dash);
      return td;
    }
    if (game.achievements_total === 0) {
      var none = document.createElement("span");
      none.className = "badge text-bg-light text-muted border";
      none.textContent = t("achievements.none");
      td.appendChild(none);
      return td;
    }
    var unlocked = game.achievements_unlocked || 0;
    var pct = Math.round((unlocked / game.achievements_total) * 100);
    var label = document.createElement("div");
    label.className = "small text-nowrap d-inline-flex align-items-center gap-1 tabular-nums";
    if (pct === 100) {
      label.classList.add("text-success", "fw-semibold");
      var trophy = window.uiCommon.createIcon("trophy", 13);
      if (trophy) {
        label.appendChild(trophy);
      }
    }
    var text = document.createElement("span");
    text.textContent = unlocked + " / " + game.achievements_total + " (" + pct + "%)";
    label.appendChild(text);
    td.appendChild(label);

    var wrap = document.createElement("div");
    wrap.className = "progress achievement-bar-wrap mt-1";
    var bar = document.createElement("div");
    var barClass = "progress-bar";
    if (pct === 100) {
      barClass += " is-complete";
    } else if (pct === 0) {
      barClass += " bg-secondary opacity-50";
    }
    bar.className = barClass;
    bar.setAttribute("role", "progressbar");
    bar.setAttribute("aria-valuenow", String(pct));
    bar.setAttribute("aria-valuemin", "0");
    bar.setAttribute("aria-valuemax", "100");
    bar.style.width = pct + "%";
    wrap.appendChild(bar);
    td.appendChild(wrap);
    return td;
  }

  function actionButton(iconName, label, className, handler) {
    var button = document.createElement("button");
    button.type = "button";
    button.className = "btn btn-sm " + className + " me-1 d-inline-flex align-items-center gap-1";
    var svg = window.uiCommon.createIcon(iconName, 13);
    if (svg) {
      button.appendChild(svg);
    }
    var span = document.createElement("span");
    span.textContent = label;
    button.appendChild(span);
    button.addEventListener("click", handler);
    return button;
  }

  function genreLabel(genre) {
    return currentLang() === "en"
      ? (genre.name_en || genre.name_zh)
      : (genre.name_zh || genre.name_en);
  }

  function renderGenresCell(game) {
    var genreCell = document.createElement("td");
    var genres = game.genres || [];
    if (!genres.length) {
      var none = document.createElement("span");
      none.className = "text-muted small";
      none.textContent = "—";
      genreCell.appendChild(none);
      return genreCell;
    }

    var maxVisible = 2;
    genres.slice(0, maxVisible).forEach(function (genre) {
      var badge = document.createElement("span");
      badge.className = "badge text-bg-light border me-1 genre-chip";
      badge.textContent = genreLabel(genre);
      if (genre.genre_id) {
        badge.setAttribute("title", t("library.filter_by_genre"));
        badge.addEventListener("click", function () {
          qs("filter-genre").value = String(genre.genre_id);
          state.offset = 0;
          load();
        });
      }
      genreCell.appendChild(badge);
    });

    if (genres.length > maxVisible) {
      var extra = document.createElement("span");
      extra.className = "badge text-bg-secondary";
      extra.textContent = "+" + (genres.length - maxVisible);
      extra.setAttribute("title", genres.map(genreLabel).join(" · "));
      genreCell.appendChild(extra);
    }
    return genreCell;
  }

  function acqToneClass(value) {
    return "acq-tone-" + (ACQUISITION_VALUES.indexOf(value) >= 0 ? value : "unknown");
  }

  function renderAcquisitionCell(game) {
    var acq = document.createElement("td");
    var select = document.createElement("select");
    select.className = "form-select form-select-sm acq-inline-select " + acqToneClass(game.acquisition_type);
    select.setAttribute("aria-label", t("col.acquisition"));
    ACQUISITION_VALUES.forEach(function (val) {
      var option = document.createElement("option");
      option.value = val;
      option.textContent = t("status." + val);
      select.appendChild(option);
    });
    select.value = game.acquisition_type;

    var hint = null;
    if (game.is_free_to_play === true && game.acquisition_type === "unknown") {
      hint = document.createElement("div");
      hint.className = "acq-store-hint";
      hint.textContent = t("library.store_free_hint");
    }

    select.addEventListener("change", function () {
      var prev = game.acquisition_type;
      var next = select.value;
      if (next === prev) {
        return;
      }
      // 避免重复保存；请求失败时恢复原来的选项。
      select.disabled = true;
      select.className = "form-select form-select-sm acq-inline-select " + acqToneClass(next);
      request("/api/games/" + game.game_id, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ acquisition_type: next })
      })
        .then(function (updated) {
          game.acquisition_type = updated.acquisition_type;
          select.value = updated.acquisition_type;
          select.className = "form-select form-select-sm acq-inline-select " + acqToneClass(updated.acquisition_type);
          if (hint && updated.acquisition_type !== "unknown") {
            hint.remove();
            hint = null;
          }
          toast(t("msg.updated"), false);
          loadFreeCandidates();
        })
        .catch(function (err) {
          select.value = prev;
          select.className = "form-select form-select-sm acq-inline-select " + acqToneClass(prev);
          toast(t("msg.error") + ": " + err.message, true);
        })
        .finally(function () {
          select.disabled = false;
        });
    });
    acq.appendChild(select);
    if (hint) {
      acq.appendChild(hint);
    }
    return acq;
  }

  function syncBulkCompleteDefault() {
    var acq = qs("bulk-acquisition");
    var box = qs("bulk-complete");
    if (!acq || !box) {
      return;
    }
    box.checked = Boolean(FREE_ACQUISITION_VALUES[acq.value]);
  }

  function selectedGameIds() {
    return Object.keys(state.selected)
      .filter(function (key) { return Boolean(state.selected[key]); })
      .map(function (key) { return Number(key); });
  }

  function syncBulkBar() {
    var bar = qs("bulk-bar");
    var master = qs("select-all-page");
    var ids = selectedGameIds();
    if (bar) {
      bar.classList.toggle("d-none", ids.length === 0);
      if (ids.length > 0) {
        qs("bulk-selected-count").textContent = t("library.bulk_selected", { n: ids.length });
      }
    }
    if (master) {
      var totalOnPage = state.items.length;
      var checkedOnPage = state.items.filter(function (g) {
        return Boolean(state.selected[String(g.game_id)]);
      }).length;
      master.disabled = totalOnPage === 0;
      master.checked = totalOnPage > 0 && checkedOnPage === totalOnPage;
      master.indeterminate = checkedOnPage > 0 && checkedOnPage < totalOnPage;
    }
  }

  function renderRow(game) {
    var tr = document.createElement("tr");

    var checkCell = document.createElement("td");
    checkCell.className = "library-select-col";
    var checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.className = "form-check-input library-row-select";
    checkbox.checked = Boolean(state.selected[String(game.game_id)]);
    checkbox.setAttribute("aria-label", t("library.select_game"));
    checkbox.addEventListener("change", function () {
      if (checkbox.checked) {
        state.selected[String(game.game_id)] = true;
      } else {
        delete state.selected[String(game.game_id)];
      }
      syncBulkBar();
    });
    checkCell.appendChild(checkbox);
    tr.appendChild(checkCell);

    var nameCell = document.createElement("td");
    var nameWrap = document.createElement("div");
    nameWrap.className = "d-flex align-items-center gap-2";
    nameWrap.appendChild(renderThumb(game));

    var info = document.createElement("div");
    info.className = "min-w-0";
    var titleRow = document.createElement("div");
    titleRow.className = "d-flex align-items-center gap-2 flex-wrap";
    var title = document.createElement("span");
    title.className = "fw-medium";
    title.textContent = game.game_name;
    titleRow.appendChild(title);
    if (game.is_hidden) {
      var hidden = document.createElement("span");
      hidden.className = "badge text-bg-dark";
      hidden.textContent = t("form.hidden");
      titleRow.appendChild(hidden);
    }
    info.appendChild(titleRow);

    var meta = document.createElement("small");
    meta.className = "text-muted d-block";
    var parts = [t("source." + game.source)];
    if (game.steam_appid) {
      parts.push("AppID " + game.steam_appid);
    }
    if (game.developer) {
      parts.push(game.developer);
    }
    meta.textContent = parts.join(" · ");
    info.appendChild(meta);
    nameWrap.appendChild(info);
    nameCell.appendChild(nameWrap);
    tr.appendChild(nameCell);

    tr.appendChild(renderGenresCell(game));

    var minutesCell = document.createElement("td");
    minutesCell.className = "text-end text-nowrap tabular-nums";
    if (game.play_minutes === 0) {
      var dot = document.createElement("span");
      dot.className = "unstarted-dot";
      dot.setAttribute("title", t("library.unstarted_tag"));
      minutesCell.appendChild(dot);
      var zeroText = document.createElement("span");
      zeroText.className = "text-muted";
      zeroText.textContent = minutesLabel(0);
      minutesCell.appendChild(zeroText);
    } else {
      minutesCell.classList.add("fw-medium");
      minutesCell.textContent = minutesLabel(game.play_minutes);
    }
    tr.appendChild(minutesCell);

    tr.appendChild(renderAcquisitionCell(game));

    tr.appendChild(renderAchievementCell(game));

    var purchaseCell = document.createElement("td");
    purchaseCell.className = "text-center text-nowrap";
    var pLink = document.createElement("a");
    pLink.className = "purchase-link tabular-nums";
    pLink.href = "/purchases?game_id=" + encodeURIComponent(game.game_id);
    pLink.setAttribute("title", t("library.view_purchases"));
    var pCount = document.createElement("span");
    pCount.textContent = game.purchase_count === 0
      ? t("msg.no_purchase") : String(game.purchase_count);
    pLink.appendChild(pCount);
    var arrow = window.uiCommon.createIcon("arrow-right", 12);
    if (arrow) {
      pLink.appendChild(arrow);
    }
    purchaseCell.appendChild(pLink);
    tr.appendChild(purchaseCell);

    var actions = document.createElement("td");
    actions.className = "text-nowrap";
    actions.appendChild(actionButton("edit", t("btn.edit"), "btn-outline-primary", function () {
      openEditor(game);
    }));
    if (game.source === "steam" || game.is_hidden) {
      actions.appendChild(actionButton(
        game.is_hidden ? "eye" : "eye-off",
        game.is_hidden ? t("btn.unhide") : t("btn.hide"),
        "btn-outline-secondary",
        function () { setHidden(game, !game.is_hidden); }
      ));
    }
    if (game.source === "manual") {
      actions.appendChild(actionButton("trash", t("btn.delete"), "btn-outline-danger", function () {
        removeGame(game);
      }));
    }
    tr.appendChild(actions);
    return tr;
  }

  function renderList(body) {
    state.items = body.items || [];
    // 选择状态仅针对当前渲染的页面，避免沿用旧结果。
    state.selected = {};
    var tbody = qs("games-body");
    tbody.innerHTML = "";
    if (!body.items.length) {
      var row = document.createElement("tr");
      var td = document.createElement("td");
      td.colSpan = 8;
      td.className = "text-center text-muted py-4";
      td.textContent = t("msg.empty");
      row.appendChild(td);
      tbody.appendChild(row);
    } else {
      body.items.forEach(function (game) {
        tbody.appendChild(renderRow(game));
      });
    }
    state.total = body.total;
    qs("total-count").textContent = t("total", { n: body.total });
    syncBulkBar();
    renderPager();
  }

  function renderPager() {
    var page = Math.floor(state.offset / state.limit) + 1;
    var pages = Math.max(1, Math.ceil(state.total / state.limit));
    qs("page-info").textContent = page + " / " + pages;

    var from = state.total === 0 ? 0 : state.offset + 1;
    var to = Math.min(state.total, state.offset + state.limit);
    qs("page-range").textContent = t("library.range_info", {
      from: from, to: to, total: state.total
    });

    var atStart = state.offset <= 0;
    var atEnd = state.offset + state.limit >= state.total;
    qs("first-page").disabled = atStart;
    qs("prev-page").disabled = atStart;
    qs("next-page").disabled = atEnd;
    qs("last-page").disabled = atEnd;
  }

  function renderGenreFilterOptions() {
    var select = qs("filter-genre");
    if (!select) {
      return;
    }
    var keep = select.value;
    select.innerHTML = "";

    var anyOpt = document.createElement("option");
    anyOpt.value = "";
    anyOpt.textContent = t("library.any");
    select.appendChild(anyOpt);

    var uncatOpt = document.createElement("option");
    uncatOpt.value = "0";
    uncatOpt.textContent = t("library.genre_uncategorised");
    select.appendChild(uncatOpt);

    state.genres.forEach(function (genre) {
      var opt = document.createElement("option");
      opt.value = String(genre.genre_id);
      opt.textContent = genreLabel(genre);
      select.appendChild(opt);
    });
    select.value = keep;
  }

  function loadGenres() {
    return request("/api/genres")
      .then(function (body) {
        state.genres = body.items || [];
        renderGenreFilterOptions();
      })
      .catch(function () { /* keep basic All/Uncategorised options */ });
  }

  function setLoading(active) {
    var indicator = qs("loading");
    indicator.classList.toggle("d-none", !active);
    indicator.classList.toggle("d-flex", active);
    qs("games-body").classList.toggle("table-loading", active);
  }

  function load() {
    readFilters();
    setLoading(true);
    request("/api/games?" + buildQuery())
      .then(function (body) {
        renderList(body);
      })
      .catch(function (err) {
        toast(t("msg.error") + ": " + err.message, true);
      })
      .finally(function () {
        setLoading(false);
      });
  }

  function openEditor(game) {
    editingId = game ? game.game_id : null;
    qs("editor-title").textContent = game ? t("form.edit_title") : t("form.add_title");
    qs("field-name").value = game ? game.game_name : "";
    qs("field-developer").value = game && game.developer ? game.developer : "";
    qs("field-acquisition").value = game ? game.acquisition_type : "unknown";
    var acqHint = qs("field-acquisition-hint");
    if (acqHint) {
      acqHint.classList.toggle(
        "d-none",
        !(game && game.is_free_to_play === true && game.acquisition_type === "unknown")
      );
    }
    qs("field-records").checked = game ? game.purchase_records_complete : false;
    qs("field-hidden").checked = game ? game.is_hidden : false;
    qs("field-hidden").closest(".form-check").classList.toggle("d-none", !game);
    qs("editor-error").classList.add("d-none");
    var modal = bootstrap.Modal.getOrCreateInstance(qs("editor-modal"));
    modal.show();
  }

  function submitEditor() {
    var payload = {
      game_name: qs("field-name").value.trim(),
      developer: qs("field-developer").value.trim() || null,
      acquisition_type: qs("field-acquisition").value,
      purchase_records_complete: qs("field-records").checked,
      is_hidden: qs("field-hidden").checked
    };
    var isEdit = editingId !== null;
    var url = isEdit ? "/api/games/" + editingId : "/api/games";
    var options = {
      method: isEdit ? "PUT" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    };

    request(url, options)
      .then(function () {
        bootstrap.Modal.getOrCreateInstance(qs("editor-modal")).hide();
        toast(t(isEdit ? "msg.updated" : "msg.created"), false);
        load();
        loadFreeCandidates();
      })
      .catch(function (err) {
        var box = qs("editor-error");
        box.textContent = err.message;
        box.classList.remove("d-none");
      });
  }

  function setHidden(game, hidden) {
    request("/api/games/" + game.game_id, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ is_hidden: hidden })
    })
      .then(function () {
        toast(t(hidden ? "msg.hidden" : "msg.unhidden"), false);
        load();
        loadFreeCandidates();
      })
      .catch(function (err) {
        toast(t("msg.error") + ": " + err.message, true);
      });
  }

  function removeGame(game) {
    window.uiCommon.confirmDialog(t("msg.confirm_delete")).then(function (ok) {
      if (!ok) {
        return;
      }
      request("/api/games/" + game.game_id + "?force=true", { method: "DELETE" })
        .then(function () {
          toast(t("msg.deleted"), false);
          load();
        })
        .catch(function (err) {
          toast(t("msg.error") + ": " + err.message, true);
        });
    });
  }

  function showPrivacyHelp() {
    var box = qs("library-privacy-notice");
    if (box && window.uiCommon && typeof window.uiCommon.showPrivacyHelpAlert === "function") {
      window.uiCommon.showPrivacyHelpAlert(box);
    }
  }

  function hidePrivacyHelp() {
    var box = qs("library-privacy-notice");
    if (box) {
      box.classList.add("d-none");
    }
  }

  function sync() {
    var button = qs("sync-button");
    var label = button.querySelector(".btn-label");
    hidePrivacyHelp();
    button.disabled = true;
    if (label) label.textContent = t("library.syncing");
    request("/api/steam/sync", { method: "POST" })
      .then(function (body) {
        toast(t("msg.sync_ok") + " (" + body.fetched_count + ")", false);
        load();
        loadFreeCandidates();
      })
      .catch(function (err) {
        var message = err.message;
        if (err.code === "privacy") {
          message = t("login.error_privacy");
          showPrivacyHelp();
        } else if (err.code === "config") {
          message = t("login.error_config");
        } else if (err.code === "api_key_rejected") {
          message = t("login.error_api_key_rejected");
        }
        toast(t("msg.sync_fail") + ": " + message, true);
      })
      .finally(function () {
        button.disabled = false;
        if (label) label.textContent = t("library.sync");
      });
  }

  function toggleButton(id, visible) {
    var button = qs(id);
    if (button) {
      button.classList.toggle("d-none", !visible);
    }
  }

  function renderSkippedGames() {
    qs("enrich-skipped").textContent = skippedGames.length ? t("library.enrich_skipped", {
      count: skippedGames.length,
      games: skippedGames.map(function (game) {
        return game.name ? game.name + " (AppID " + game.appid + ")" : "AppID " + game.appid;
      }).join(", ")
    }) : "";
  }

  function showSkippedGames(appids) {
    skippedGames = appids.map(function (appid) { return { appid: appid, name: "" }; });
    var currentSkipped = skippedGames;
    renderSkippedGames();
    if (!skippedGames.length) return;

    function findNames(offset) {
      return request("/api/games?source=steam&limit=200&offset=" + offset).then(function (body) {
        if (skippedGames !== currentSkipped) return;
        body.items.forEach(function (game) {
          skippedGames.forEach(function (skipped) {
            if (game.steam_appid === skipped.appid) skipped.name = game.game_name;
          });
        });
        renderSkippedGames();
        if (skippedGames.some(function (game) { return !game.name; }) &&
            offset + body.items.length < body.total && body.items.length) {
          return findNames(offset + body.items.length);
        }
      });
    }
    findNames(0).catch(function () { /* AppIDs remain visible if names cannot be loaded. */ });
  }

  // account.js (loaded on every page) consumes the one-shot notice and
  // broadcasts the auth state; enrich requires login, while achievement sync
  // supports either a logged-in session or a configured fallback SteamID64.
  document.addEventListener("steam:auth", function (event) {
    var detail = event.detail || {};
    var authed = Boolean(detail.authenticated);
    toggleButton("enrich-button", authed);
    toggleButton("achievements-button", authed || Boolean(detail.configured_fallback));
  });

  var batchStatus = {};

  function setBatchStatus(statusId, key, vars, rawText, isWarning) {
    var el = qs(statusId);
    if (el) {
      el.classList.toggle("text-muted", !isWarning);
      el.classList.toggle("text-warning-emphasis", Boolean(isWarning));
      el.classList.toggle("fw-medium", Boolean(isWarning));
    }
    if (key) {
      batchStatus[statusId] = { key: key, vars: vars || {} };
      if (el) el.textContent = t(key, vars);
    } else {
      delete batchStatus[statusId];
      if (el) el.textContent = rawText || "";
    }
  }

  function refreshBatchStatuses() {
    Object.keys(batchStatus).forEach(function (statusId) {
      var entry = batchStatus[statusId];
      var el = qs(statusId);
      if (el) el.textContent = t(entry.key, entry.vars);
    });
  }

  function syncErrorDisplay(code, fallbackMessage) {
    var map = {
      privacy: "login.error_privacy",
      config: "login.error_config",
      api_key_rejected: "login.error_api_key_rejected"
    };
    if (map[code]) {
      return { key: map[code] };
    }
    return fallbackMessage ? { raw: fallbackMessage } : { key: "msg.sync_fail" };
  }

  function closeBatchProgress(progressId, closeId, statusId, onClose) {
    var progress = qs(progressId);
    var closeBtn = qs(closeId);
    if (progress) progress.classList.add("d-none");
    if (closeBtn) closeBtn.classList.add("d-none");
    setBatchStatus(statusId, null, null, "");
    if (onClose) onClose();
  }

  // 按批请求并更新进度，允许跳过失败项目后继续。
  function runBatchSync(cfg) {
    var button = qs(cfg.buttonId);
    var progress = qs(cfg.progressId);
    var closeBtn = qs(cfg.closeId);
    var bar = qs(cfg.barId);
    var pctBadge = qs(cfg.pctId);
    var skip = [];
    var processedTotal = 0;
    var failedTotal = 0;
    var lastPct = 0;

    if (cfg.onStart) cfg.onStart();
    hidePrivacyHelp();
    button.disabled = true;
    if (closeBtn) closeBtn.classList.add("d-none");
    progress.classList.remove("d-none");
    bar.classList.add("progress-bar-animated");
    bar.style.width = "0%";
    if (pctBadge) pctBadge.textContent = "0%";
    setBatchStatus(cfg.statusId, cfg.runningKey);

    function finish(reload) {
      button.disabled = false;
      if (closeBtn && !progress.classList.contains("d-none")) {
        closeBtn.classList.remove("d-none");
      }
      if (reload) {
        loadGenres();
        loadFreeCandidates();
        load();
      }
    }

    function runBatch() {
      request(cfg.url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ limit: 10, skip_appids: skip })
      }).then(function (body) {
        processedTotal += body.processed;
        failedTotal += body.failed;
        // 将已完成或跳过的 AppID 带入下一批请求，
        // 避免本轮反复选择服务端暂时无法处理的游戏。
        var addedSkip = false;
        (body[cfg.skipKey] || []).forEach(function (appid) {
          if (skip.indexOf(appid) === -1) {
            skip.push(appid);
            addedSkip = true;
          }
        });
        if (cfg.onBatch) cfg.onBatch(body, skip, addedSkip);

        var remaining = body.remaining;
        bar.classList.remove("progress-bar-animated");

        if (body.db_error || remaining < 0) {
          // The database dropped mid-batch; keep the last real progress
          // instead of faking completion.
          bar.style.width = lastPct + "%";
          if (pctBadge) pctBadge.textContent = lastPct + "%";
          setBatchStatus(cfg.statusId, cfg.dbErrorKey, null, null, true);
          finish(cfg.hasUpdates());
          return;
        }

        var total = processedTotal + remaining;
        var pct = total > 0 ? Math.round((processedTotal / total) * 100) : 100;
        lastPct = pct;
        bar.style.width = pct + "%";
        if (pctBadge) pctBadge.textContent = pct + "%";

        if (body.rate_limited) {
          setBatchStatus(cfg.statusId, cfg.rateLimitedKey, null, null, true);
          finish(cfg.hasUpdates());
          return;
        }
        if (body.error_code) {
          var errDisp = syncErrorDisplay(body.error_code, body.message);
          setBatchStatus(cfg.statusId, errDisp.key, null, errDisp.raw, true);
          if (body.error_code === "privacy") {
            showPrivacyHelp();
          }
          finish(cfg.hasUpdates());
          return;
        }

        var stepDisp = cfg.statusDisplay(processedTotal, remaining);
        setBatchStatus(cfg.statusId, stepDisp.key, stepDisp.vars);

        // 批次没有进展时停止，避免请求无限循环。
        if (remaining > 0 && body.processed > 0) {
          bar.classList.add("progress-bar-animated");
          runBatch();
          return;
        }

        var doneDisp = cfg.doneDisplay(failedTotal);
        setBatchStatus(cfg.statusId, doneDisp.key, doneDisp.vars);
        finish(true);
      }).catch(function (err) {
        progress.classList.add("d-none");
        setBatchStatus(cfg.statusId, null, null, "");
        toast(t("msg.error") + ": " + err.message, true);
        finish(cfg.hasUpdates());
      });
    }

    runBatch();
  }

  function syncAchievements() {
    var updatedTotal = 0;
    var noneTotal = 0;
    runBatchSync({
      buttonId: "achievements-button",
      progressId: "achievements-progress",
      closeId: "achievements-close",
      barId: "achievements-bar",
      pctId: "achievements-pct",
      statusId: "achievements-status",
      url: "/api/steam/achievements",
      skipKey: "done_appids",
      runningKey: "library.achievements_running",
      dbErrorKey: "library.achievements_db_error",
      rateLimitedKey: "library.achievements_rate_limited",
      onBatch: function (body) {
        updatedTotal += body.updated;
        noneTotal += body.no_achievements;
      },
      hasUpdates: function () { return updatedTotal + noneTotal > 0; },
      statusDisplay: function (done, remaining) {
        return {
          key: "library.achievements_status",
          vars: { done: done, updated: updatedTotal, none: noneTotal, remaining: remaining }
        };
      },
      doneDisplay: function (failed) {
        return failed > 0
          ? {
            key: "library.achievements_done_with_failures",
            vars: { updated: updatedTotal, none: noneTotal, failed: failed }
          }
          : {
            key: "library.achievements_done",
            vars: { updated: updatedTotal, none: noneTotal }
          };
      }
    });
  }

  function enrich() {
    var enrichedTotal = 0;
    runBatchSync({
      buttonId: "enrich-button",
      progressId: "enrich-progress",
      closeId: "enrich-close",
      barId: "enrich-bar",
      pctId: "enrich-pct",
      statusId: "enrich-status",
      url: "/api/steam/enrich",
      skipKey: "skipped_appids",
      runningKey: "library.enrich_running",
      dbErrorKey: "library.enrich_db_error",
      rateLimitedKey: "library.enrich_rate_limited",
      onStart: function () {
        skippedGames = [];
        renderSkippedGames();
      },
      onBatch: function (body, skip, addedSkip) {
        enrichedTotal += body.enriched;
        if (addedSkip) showSkippedGames(skip);
      },
      hasUpdates: function () { return enrichedTotal > 0; },
      statusDisplay: function (done, remaining) {
        return {
          key: "library.enrich_status",
          vars: { done: done, enriched: enrichedTotal, remaining: remaining }
        };
      },
      doneDisplay: function (failed) {
        return failed > 0
          ? {
            key: "library.enrich_done_with_failures",
            vars: { enriched: enrichedTotal, failed: failed }
          }
          : {
            key: "library.enrich_done",
            vars: { enriched: enrichedTotal }
          };
      }
    });
  }

  function applyBulkUpdate() {
    var ids = selectedGameIds();
    if (!ids.length) {
      return;
    }
    var acq = qs("bulk-acquisition").value;
    var payload = {
      game_ids: ids,
      acquisition_type: acq
    };
    // 未勾选时省略该字段，保留原有的记录完整性设置，
    // 而不是将其重置为 false。
    if (qs("bulk-complete").checked) {
      payload.purchase_records_complete = true;
    }
    var btn = qs("bulk-apply");
    btn.disabled = true;
    request("/api/games/bulk", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    })
      .then(function (body) {
        toast(t("library.bulk_done", { n: body.updated_count }), false);
        load();
        loadFreeCandidates();
      })
      .catch(function (err) {
        toast(t("msg.error") + ": " + err.message, true);
      })
      .finally(function () {
        btn.disabled = false;
      });
  }

  function renderStoreFreeBanner() {
    var banner = qs("store-free-banner");
    if (!banner) {
      return;
    }
    var visible = state.freeCandidates > 0 && !state.freeBannerDismissed;
    banner.classList.toggle("d-none", !visible);
    if (!visible) {
      return;
    }
    qs("store-free-text").textContent = t("library.store_free_banner", { n: state.freeCandidates });
    var filterBtn = qs("store-free-filter");
    if (filterBtn) {
      filterBtn.textContent = t(
        state.freeUnknownOnly ? "library.store_free_show_all" : "library.store_free_view"
      );
      filterBtn.classList.toggle("active", state.freeUnknownOnly);
    }
  }

  function loadFreeCandidates() {
    return request("/api/games/free-candidates")
      .then(function (body) {
        state.freeCandidates = Number(body.count || 0);
        if (state.freeCandidates === 0 && state.freeUnknownOnly) {
          state.freeUnknownOnly = false;
        }
        renderStoreFreeBanner();
      })
      .catch(function () { /* optional hint banner */ });
  }

  // 由用户确认后应用商店免费候选，避免自动覆盖个人判断。
  function applyStoreFreeCandidates() {
    var count = state.freeCandidates;
    if (count <= 0) {
      return;
    }
    window.uiCommon.confirmDialog(t("library.store_free_confirm", { n: count })).then(function (ok) {
      if (!ok) {
        return;
      }
      var btn = qs("store-free-apply");
      if (btn) btn.disabled = true;
      request("/api/games/apply-store-free", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mark_records_complete: Boolean(qs("store-free-complete") && qs("store-free-complete").checked)
        })
      })
        .then(function (body) {
          state.freeUnknownOnly = false;
          toast(t("library.store_free_done", { n: body.updated_count }), false);
          load();
          loadFreeCandidates();
        })
        .catch(function (err) {
          toast(t("msg.error") + ": " + err.message, true);
        })
        .finally(function () {
          if (btn) btn.disabled = false;
        });
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    var banner = qs("guest-banner");
    var dismiss = qs("guest-dismiss");
    if (banner) {
      try {
        if (localStorage.getItem(GUEST_DISMISS_KEY) === "1") {
          banner.classList.add("d-none");
        }
      } catch (e) { /* ignore */ }
    }
    if (dismiss && banner) {
      dismiss.addEventListener("click", function () {
        banner.classList.add("d-none");
        try {
          localStorage.setItem(GUEST_DISMISS_KEY, "1");
        } catch (e) { /* ignore */ }
      });
    }
    if (qs("achievements-button")) {
      qs("achievements-button").addEventListener("click", syncAchievements);
    }
    if (qs("enrich-button")) {
      qs("enrich-button").addEventListener("click", enrich);
    }
    [
      {
        closeId: "achievements-close",
        progressId: "achievements-progress",
        statusId: "achievements-status"
      },
      {
        closeId: "enrich-close",
        progressId: "enrich-progress",
        statusId: "enrich-status",
        onClose: function () {
          skippedGames = [];
          renderSkippedGames();
        }
      }
    ].forEach(function (item) {
      var closeBtn = qs(item.closeId);
      if (closeBtn) {
        closeBtn.addEventListener("click", function () {
          closeBatchProgress(item.progressId, item.closeId, item.statusId, item.onClose);
        });
      }
    });

    qs("search-form").addEventListener("submit", function (event) {
      event.preventDefault();
      state.offset = 0;
      load();
    });
    qs("reset-button").addEventListener("click", function () {
      qs("filter-search").value = "";
      qs("filter-source").value = "";
      qs("filter-acquisition").value = "";
      qs("filter-genre").value = "";
      qs("filter-sort").value = "name_asc";
      qs("filter-hidden").checked = false;
      state.freeUnknownOnly = false;
      renderStoreFreeBanner();
      state.offset = 0;
      load();
    });
    ["filter-source", "filter-acquisition", "filter-genre", "filter-sort", "filter-hidden"]
      .forEach(function (id) {
        qs(id).addEventListener("change", function () {
          if (id === "filter-acquisition") {
            state.freeUnknownOnly = false;
            renderStoreFreeBanner();
          }
          state.offset = 0;
          load();
        });
      });
    if (qs("store-free-filter")) {
      qs("store-free-filter").addEventListener("click", function () {
        state.freeUnknownOnly = !state.freeUnknownOnly;
        state.offset = 0;
        renderStoreFreeBanner();
        load();
      });
    }
    if (qs("store-free-apply")) {
      qs("store-free-apply").addEventListener("click", applyStoreFreeCandidates);
    }
    if (qs("store-free-dismiss")) {
      qs("store-free-dismiss").addEventListener("click", function () {
        state.freeBannerDismissed = true;
        renderStoreFreeBanner();
        if (state.freeUnknownOnly) {
          state.freeUnknownOnly = false;
          state.offset = 0;
          load();
        }
      });
    }
    qs("add-button").addEventListener("click", function () { openEditor(null); });
    qs("sync-button").addEventListener("click", sync);
    qs("editor-save").addEventListener("click", submitEditor);
    if (qs("select-all-page")) {
      qs("select-all-page").addEventListener("change", function () {
        var checked = qs("select-all-page").checked;
        state.items.forEach(function (game) {
          if (checked) {
            state.selected[String(game.game_id)] = true;
          } else {
            delete state.selected[String(game.game_id)];
          }
        });
        var boxes = qs("games-body").querySelectorAll(".library-row-select");
        for (var i = 0; i < boxes.length; i += 1) {
          boxes[i].checked = checked;
        }
        syncBulkBar();
      });
    }
    if (qs("bulk-acquisition")) {
      qs("bulk-acquisition").addEventListener("change", syncBulkCompleteDefault);
      syncBulkCompleteDefault();
    }
    if (qs("bulk-apply")) {
      qs("bulk-apply").addEventListener("click", applyBulkUpdate);
    }
    if (qs("bulk-clear")) {
      qs("bulk-clear").addEventListener("click", function () {
        state.selected = {};
        var boxes = qs("games-body").querySelectorAll(".library-row-select");
        for (var i = 0; i < boxes.length; i += 1) {
          boxes[i].checked = false;
        }
        syncBulkBar();
      });
    }

    qs("page-size").addEventListener("change", function () {
      state.limit = parseInt(qs("page-size").value, 10) || 20;
      state.offset = 0;
      load();
    });
    qs("first-page").addEventListener("click", function () {
      state.offset = 0;
      load();
    });
    qs("prev-page").addEventListener("click", function () {
      state.offset = Math.max(0, state.offset - state.limit);
      load();
    });
    qs("next-page").addEventListener("click", function () {
      state.offset += state.limit;
      load();
    });
    qs("last-page").addEventListener("click", function () {
      var pages = Math.max(1, Math.ceil(state.total / state.limit));
      state.offset = (pages - 1) * state.limit;
      load();
    });

    document.addEventListener("languagechange", function () {
      renderGenreFilterOptions();
      renderSkippedGames();
      refreshBatchStatuses();
      renderStoreFreeBanner();
      load();
    });

    loadGenres();
    loadFreeCandidates();
    load();
  });
})();

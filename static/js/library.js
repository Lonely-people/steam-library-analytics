/* Library page behaviour: fetch, filter, create, edit, hide, delete. */
(function () {
  "use strict";

  var state = { limit: 20, offset: 0, total: 0, filters: {} };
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
    var box = qs("toast-box");
    var el = document.createElement("div");
    el.className = "toast align-items-center text-white border-0 mb-2 " +
      (isError ? "bg-danger" : "bg-success");
    el.setAttribute("role", "alert");
    el.innerHTML =
      '<div class="d-flex"><div class="toast-body"></div>' +
      '<button type="button" class="btn-close btn-close-white me-2 m-auto" ' +
      'data-bs-dismiss="toast"></button></div>';
    el.querySelector(".toast-body").textContent = message;
    box.appendChild(el);
    var instance = new bootstrap.Toast(el, { delay: 3000 });
    instance.show();
    el.addEventListener("hidden.bs.toast", function () {
      el.remove();
    });
  }

  function request(url, options) {
    return fetch(url, options).then(function (response) {
      return response.json().catch(function () {
        return {};
      }).then(function (body) {
        if (!response.ok) {
          var message = body && body.error ? body.error : ("HTTP " + response.status);
          var error = new Error(message);
          error.code = body && body.error_code;
          throw error;
        }
        return body;
      });
    });
  }

  function readFilters() {
    state.filters = {
      search: qs("filter-search").value.trim(),
      source: qs("filter-source").value,
      acquisition_type: qs("filter-acquisition").value,
      completion_status: qs("filter-completion").value,
      include_hidden: qs("filter-hidden").checked ? "true" : ""
    };
  }

  function buildQuery() {
    var params = new URLSearchParams();
    Object.keys(state.filters).forEach(function (key) {
      if (state.filters[key]) {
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

  function statusBadge(value, prefix) {
    var span = document.createElement("span");
    var tone = {
      paid: "text-bg-primary",
      free_to_play: "text-bg-success",
      free_claimed: "text-bg-info",
      gift: "text-bg-warning",
      unknown: "text-bg-secondary",
      playing: "text-bg-info",
      completed: "text-bg-success",
      abandoned: "text-bg-danger",
      not_applicable: "text-bg-secondary"
    }[value] || "text-bg-secondary";
    span.className = "badge " + tone;
    span.textContent = t(prefix + "." + value);
    return span;
  }

  function cell(text) {
    var td = document.createElement("td");
    td.textContent = text;
    return td;
  }

  function actionButton(label, className, handler) {
    var button = document.createElement("button");
    button.type = "button";
    button.className = "btn btn-sm " + className + " me-1";
    button.textContent = label;
    button.addEventListener("click", handler);
    return button;
  }

  function renderRow(game) {
    var tr = document.createElement("tr");

    var nameCell = document.createElement("td");
    var title = document.createElement("div");
    title.textContent = game.game_name;
    nameCell.appendChild(title);
    var meta = document.createElement("small");
    meta.className = "text-muted";
    var parts = [t("source." + game.source)];
    if (game.steam_appid) {
      parts.push("AppID " + game.steam_appid);
    }
    if (game.developer) {
      parts.push(game.developer);
    }
    meta.textContent = parts.join(" · ");
    nameCell.appendChild(meta);
    if (game.is_hidden) {
      var hidden = document.createElement("span");
      hidden.className = "badge text-bg-dark ms-2";
      hidden.textContent = t("form.hidden");
      nameCell.appendChild(hidden);
    }
    tr.appendChild(nameCell);

    var genreCell = document.createElement("td");
    var genres = game.genres || [];
    if (genres.length) {
      genres.forEach(function (genre) {
        var badge = document.createElement("span");
        badge.className = "badge text-bg-light border me-1";
        badge.textContent = currentLang() === "en"
          ? (genre.name_en || genre.name_zh)
          : (genre.name_zh || genre.name_en);
        genreCell.appendChild(badge);
      });
    } else {
      var none = document.createElement("span");
      none.className = "text-muted small";
      none.textContent = "—";
      genreCell.appendChild(none);
    }
    tr.appendChild(genreCell);

    tr.appendChild(cell(minutesLabel(game.play_minutes)));

    var acq = document.createElement("td");
    acq.appendChild(statusBadge(game.acquisition_type, "status"));
    tr.appendChild(acq);

    var completion = document.createElement("td");
    completion.appendChild(statusBadge(game.completion_status, "completion"));
    tr.appendChild(completion);

    tr.appendChild(cell(game.progress_percent === null ? "—" : game.progress_percent + "%"));
    tr.appendChild(cell(game.purchase_count === 0 ? t("msg.no_purchase") : String(game.purchase_count)));

    var actions = document.createElement("td");
    actions.className = "text-nowrap";
    actions.appendChild(actionButton(t("btn.edit"), "btn-outline-primary", function () {
      openEditor(game);
    }));
    if (game.source === "steam" || game.is_hidden) {
      actions.appendChild(actionButton(
        game.is_hidden ? t("btn.unhide") : t("btn.hide"),
        "btn-outline-secondary",
        function () { setHidden(game, !game.is_hidden); }
      ));
    }
    if (game.source === "manual") {
      actions.appendChild(actionButton(t("btn.delete"), "btn-outline-danger", function () {
        removeGame(game);
      }));
    }
    tr.appendChild(actions);
    return tr;
  }

  function renderList(body) {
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
    renderPager();
  }

  function renderPager() {
    var page = Math.floor(state.offset / state.limit) + 1;
    var pages = Math.max(1, Math.ceil(state.total / state.limit));
    qs("page-info").textContent = page + " / " + pages;
    qs("prev-page").disabled = state.offset <= 0;
    qs("next-page").disabled = state.offset + state.limit >= state.total;
  }

  function load() {
    readFilters();
    qs("loading").classList.remove("d-none");
    request("/api/games?" + buildQuery())
      .then(function (body) {
        renderList(body);
      })
      .catch(function (err) {
        toast(t("msg.error") + ": " + err.message, true);
      })
      .finally(function () {
        qs("loading").classList.add("d-none");
      });
  }

  function openEditor(game) {
    editingId = game ? game.game_id : null;
    qs("editor-title").textContent = game ? t("form.edit_title") : t("form.add_title");
    qs("field-name").value = game ? game.game_name : "";
    qs("field-developer").value = game && game.developer ? game.developer : "";
    qs("field-acquisition").value = game ? game.acquisition_type : "unknown";
    qs("field-completion").value = game ? game.completion_status : "unknown";
    qs("field-progress").value =
      game && game.progress_percent !== null ? game.progress_percent : "";
    qs("field-records").checked = game ? game.purchase_records_complete : false;
    qs("field-hidden").checked = game ? game.is_hidden : false;
    qs("field-hidden").closest(".form-check").classList.toggle("d-none", !game);
    qs("editor-error").classList.add("d-none");
    var modal = bootstrap.Modal.getOrCreateInstance(qs("editor-modal"));
    modal.show();
  }

  function readProgress() {
    // Return {value} for a valid whole-number percentage, {value: null} for
    // an empty field, and {} for input that must not be submitted. parseInt
    // would silently truncate 50.5 to 50, and a non-numeric value would turn
    // into NaN -> JSON null and wipe a stored progress, so validate first.
    var input = qs("field-progress");
    // A number input reports invalid text (e.g. "12e", "--5") as an empty
    // value with validity.badInput set; treating that as blank would clear
    // the stored progress the user never meant to touch.
    if (input.validity && input.validity.badInput) {
      return {};
    }
    var raw = input.value.trim();
    if (raw === "") {
      return { value: null };
    }
    if (!/^\d+$/.test(raw)) {
      return {};
    }
    var value = Number(raw);
    if (value < 0 || value > 100) {
      return {};
    }
    return { value: value };
  }

  function submitEditor() {
    var progress = readProgress();
    if (!("value" in progress)) {
      var box = qs("editor-error");
      box.textContent = t("msg.progress_invalid");
      box.classList.remove("d-none");
      return;
    }
    var payload = {
      game_name: qs("field-name").value.trim(),
      developer: qs("field-developer").value.trim() || null,
      acquisition_type: qs("field-acquisition").value,
      completion_status: qs("field-completion").value,
      progress_percent: progress.value,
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
      })
      .catch(function (err) {
        toast(t("msg.error") + ": " + err.message, true);
      });
  }

  function removeGame(game) {
    if (!window.confirm(t("msg.confirm_delete"))) {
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
  }

  function sync() {
    var button = qs("sync-button");
    button.disabled = true;
    button.textContent = t("library.syncing");
    request("/api/steam/sync", { method: "POST" })
      .then(function (body) {
        toast(t("msg.sync_ok") + " (" + body.fetched_count + ")", false);
        load();
      })
      .catch(function (err) {
        var message = err.code === "api_key_rejected"
          ? t("login.error_api_key_rejected") : err.message;
        toast(t("msg.sync_fail") + ": " + message, true);
      })
      .finally(function () {
        button.disabled = false;
        button.textContent = t("library.sync");
      });
  }

  function showEnrichButton(visible) {
    var button = qs("enrich-button");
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
  // broadcasts the auth state; the enrich button depends on that state,
  // not on the notice still being present.
  document.addEventListener("steam:auth", function (event) {
    showEnrichButton(Boolean(event.detail && event.detail.authenticated));
  });

  function enrich() {
    var button = qs("enrich-button");
    var progress = qs("enrich-progress");
    var bar = qs("enrich-bar");
    var status = qs("enrich-status");
    var skip = [];
    var enrichedTotal = 0;
    var processedTotal = 0;
    var failedTotal = 0;
    var lastPct = 0;

    skippedGames = [];
    renderSkippedGames();
    button.disabled = true;
    progress.classList.remove("d-none");
    bar.classList.add("progress-bar-animated");
    bar.style.width = "0%";
    status.textContent = t("library.enrich_running");

    function runBatch() {
      request("/api/steam/enrich", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ limit: 10, skip_appids: skip })
      }).then(function (body) {
        enrichedTotal += body.enriched;
        processedTotal += body.processed;
        failedTotal += body.failed;
        var previousSkipCount = skip.length;
        (body.skipped_appids || []).forEach(function (appid) {
          if (skip.indexOf(appid) === -1) skip.push(appid);
        });
        if (skip.length !== previousSkipCount) showSkippedGames(skip);
        var remaining = body.remaining;
        bar.classList.remove("progress-bar-animated");

        if (body.db_error || remaining < 0) {
          // The database dropped mid-batch; the server told us to stop.
          // Keep the last real progress instead of faking completion.
          bar.style.width = lastPct + "%";
          status.textContent = t("library.enrich_db_error");
          finish();
          return;
        }

        var total = processedTotal + remaining;
        var pct = total > 0 ? Math.round((processedTotal / total) * 100) : 100;
        lastPct = pct;
        bar.style.width = pct + "%";
        status.textContent = t("library.enrich_status", {
          done: processedTotal, enriched: enrichedTotal, remaining: remaining
        });

        if (body.rate_limited) {
          status.textContent = t("library.enrich_rate_limited");
          finish();
          load();
          return;
        }
        if (remaining > 0 && body.processed > 0) {
          bar.classList.add("progress-bar-animated");
          runBatch();
          return;
        }
        status.textContent = failedTotal > 0
          ? t("library.enrich_done_with_failures", { enriched: enrichedTotal, failed: failedTotal })
          : t("library.enrich_done", { enriched: enrichedTotal });
        finish();
        load();
      }).catch(function (err) {
        progress.classList.add("d-none");
        toast(t("msg.error") + ": " + err.message, true);
        finish();
        // Earlier batches may already be persisted; show them.
        if (enrichedTotal > 0) {
          load();
        }
      });
    }

    function finish() {
      button.disabled = false;
    }

    runBatch();
  }

  document.addEventListener("DOMContentLoaded", function () {
    var dismiss = qs("guest-dismiss");
    if (dismiss) {
      dismiss.addEventListener("click", function () {
        qs("guest-banner").classList.add("d-none");
      });
    }
    if (qs("enrich-button")) {
      qs("enrich-button").addEventListener("click", enrich);
    }

    qs("search-form").addEventListener("submit", function (event) {
      event.preventDefault();
      state.offset = 0;
      load();
    });
    qs("reset-button").addEventListener("click", function () {
      qs("filter-search").value = "";
      qs("filter-source").value = "";
      qs("filter-acquisition").value = "";
      qs("filter-completion").value = "";
      qs("filter-hidden").checked = false;
      state.offset = 0;
      load();
    });
    ["filter-source", "filter-acquisition", "filter-completion", "filter-hidden"]
      .forEach(function (id) {
        qs(id).addEventListener("change", function () {
          state.offset = 0;
          load();
        });
      });
    qs("add-button").addEventListener("click", function () { openEditor(null); });
    qs("sync-button").addEventListener("click", sync);
    qs("editor-save").addEventListener("click", submitEditor);
    qs("prev-page").addEventListener("click", function () {
      state.offset = Math.max(0, state.offset - state.limit);
      load();
    });
    qs("next-page").addEventListener("click", function () {
      state.offset += state.limit;
      load();
    });
    document.addEventListener("languagechange", function () {
      renderSkippedGames();
      load();
    });
    load();
  });
})();

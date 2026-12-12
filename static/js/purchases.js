// 管理购买记录及导入预检、匹配和确认交互。
/* Purchases page: list, filter by game, create/edit/delete, cost summary. */
(function () {
  "use strict";

  var initialGameId = new URLSearchParams(window.location.search).get("game_id");
  var state = {
    games: [],
    editingId: null,
    filterGame: initialGameId || null,
    preview: null,
    rows: [],
    importFilter: "all"
  };

  var PAGE_SIZE = 200;

  function t(key, vars) {
    return window.i18n.t(key, vars);
  }

  function qs(id) {
    return document.getElementById(id);
  }

  function toast(message, isError) {
    window.uiCommon.toast(message, isError);
  }

  function request(url, options) {
    return window.uiCommon.request(url, options);
  }

  function money(value) {
    return window.uiCommon.money(value);
  }

  function populateGameSelect(selectEl, games, options) {
    var keepValue = options.keepValue;
    var query = (options.filterText || "").trim().toLowerCase();
    selectEl.innerHTML = "";

    if (options.includeAll) {
      var all = document.createElement("option");
      all.value = "";
      all.textContent = t("purchases.all_games");
      selectEl.appendChild(all);
    }

    var matches = games.filter(function (game) {
      if (!query) return true;
      // 即使搜索条件不匹配，也保留当前选中的游戏。
      if (keepValue && String(game.game_id) === String(keepValue)) return true;
      return game.game_name.toLowerCase().indexOf(query) !== -1;
    });

    if (!matches.length && !options.includeAll) {
      var empty = document.createElement("option");
      empty.value = "";
      empty.textContent = t("purchases.no_match");
      empty.disabled = true;
      selectEl.appendChild(empty);
    }

    matches.forEach(function (game) {
      var option = document.createElement("option");
      option.value = String(game.game_id);
      option.textContent = game.game_name +
        (game.is_hidden ? " " + t("purchases.hidden_tag") : "");
      selectEl.appendChild(option);
    });

    if (keepValue !== undefined && keepValue !== null) {
      selectEl.value = String(keepValue);
    }
  }

  function loadGames() {
    // Hidden games can still own purchase records, so both dropdowns need
    // every game, hidden ones included; they are labelled to stay distinct.
    // The API caps a page at 200, so walk pages until every game is loaded;
    // otherwise libraries over 200 games lose entries in the dropdowns.
    var collected = [];
    function fetchPage(offset) {
      return request(
        "/api/games?limit=" + PAGE_SIZE + "&offset=" + offset + "&include_hidden=true"
      )
        .then(function (body) {
          collected = collected.concat(body.items);
          if (body.items.length === PAGE_SIZE && collected.length < body.total) {
            return fetchPage(offset + PAGE_SIZE);
          }
          return collected;
        });
    }
    return fetchPage(0).then(function (games) {
      state.games = games;
      var select = qs("game-select");
      var desired = state.filterGame || select.value;
      populateGameSelect(select, state.games, {
        includeAll: true,
        keepValue: desired,
        filterText: qs("game-filter-input").value
      });
      if (state.filterGame && select.value !== String(state.filterGame)) {
        state.filterGame = null;
      }

      var modalSelect = qs("p-game");
      populateGameSelect(modalSelect, state.games, {
        includeAll: false,
        keepValue: modalSelect.value,
        filterText: qs("p-game-filter").value
      });
    });
  }

  function loadPurchases() {
    var url = "/api/purchases";
    if (state.filterGame) {
      url += "?game_id=" + encodeURIComponent(state.filterGame);
    }
    return request(url).then(function (body) {
      renderSubtotal(body.items || []);
      render(body.items || []);
    });
  }

  function renderSubtotal(items) {
    var bar = qs("purchases-summary");
    if (!items.length) {
      bar.classList.add("d-none");
      bar.innerHTML = "";
      return;
    }
    var paidSum = 0;
    var refundSum = 0;
    items.forEach(function (item) {
      var amt = Number(item.paid_amount || 0);
      if (item.status === "refunded") {
        refundSum += amt;
      } else {
        paidSum += amt;
      }
    });
    bar.classList.remove("d-none");
    bar.innerHTML = "";

    var row = document.createElement("div");
    row.className = "d-flex flex-wrap align-items-center gap-4 small";

    function chip(labelKey, val, toneClass) {
      var wrap = document.createElement("div");
      wrap.className = "d-inline-flex align-items-center gap-2";
      var label = document.createElement("span");
      label.className = "text-muted";
      label.textContent = t(labelKey) + ":";
      var value = document.createElement("strong");
      value.className = "tabular-nums " + (toneClass || "");
      value.textContent = val;
      wrap.appendChild(label);
      wrap.appendChild(value);
      return wrap;
    }

    row.appendChild(chip("purchases.filtered_count", String(items.length)));
    row.appendChild(chip("purchases.filtered_paid", money(paidSum), "text-primary"));
    if (refundSum > 0) {
      row.appendChild(chip("purchases.filtered_refunded", money(refundSum), "text-warning"));
    }
    row.appendChild(chip("purchases.filtered_net", money(paidSum), "text-success"));
    bar.appendChild(row);
  }

  function actionBtn(iconName, label, className, handler) {
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn btn-sm " + className + " d-inline-flex align-items-center gap-1";
    var svg = window.uiCommon.createIcon(iconName, 13);
    if (svg) btn.appendChild(svg);
    var span = document.createElement("span");
    span.textContent = label;
    btn.appendChild(span);
    btn.addEventListener("click", handler);
    return btn;
  }

  function render(items) {
    var tbody = qs("purchases-body");
    tbody.innerHTML = "";
    if (!items.length) {
      var row = document.createElement("tr");
      var td = document.createElement("td");
      td.colSpan = 7;
      td.className = "text-center text-muted py-4";
      td.textContent = t("purchases.empty");
      row.appendChild(td);
      tbody.appendChild(row);
      return;
    }
    items.forEach(function (item) {
      var isRefunded = item.status === "refunded";
      var tr = document.createElement("tr");
      if (isRefunded) {
        tr.className = "opacity-75";
      }

      var gameCell = document.createElement("td");
      gameCell.className = "fw-medium";
      gameCell.textContent = item.game_name;
      tr.appendChild(gameCell);

      var dateCell = document.createElement("td");
      dateCell.className = "tabular-nums text-nowrap";
      dateCell.textContent = item.purchase_date || "—";
      tr.appendChild(dateCell);

      var amountCell = document.createElement("td");
      amountCell.className = "text-end tabular-nums fw-medium " +
        (isRefunded ? "text-decoration-line-through text-muted" : "");
      amountCell.textContent = money(item.paid_amount);
      tr.appendChild(amountCell);

      var typeCell = document.createElement("td");
      typeCell.textContent = t("ptype." + item.purchase_type);
      tr.appendChild(typeCell);

      var statusCell = document.createElement("td");
      var badge = document.createElement("span");
      badge.className = "badge " +
        (isRefunded ? "text-bg-warning" : "text-bg-success");
      badge.textContent = t("pstatus." + item.status);
      statusCell.appendChild(badge);
      tr.appendChild(statusCell);

      var notesCell = document.createElement("td");
      notesCell.className = "text-muted small";
      notesCell.textContent = item.notes || "—";
      tr.appendChild(notesCell);

      var actions = document.createElement("td");
      actions.className = "text-nowrap";
      var editBtn = actionBtn("edit", t("btn.edit"), "btn-outline-primary me-1", function () {
        openEditor(item);
      });
      var delBtn = actionBtn("trash", t("btn.delete"), "btn-outline-danger", function () {
        remove(item);
      });
      actions.appendChild(editBtn);
      actions.appendChild(delBtn);
      tr.appendChild(actions);

      tbody.appendChild(tr);
    });
  }

  function renderCost(summary) {
    var panel = qs("cost-panel");
    panel.innerHTML = "";
    if (!summary) {
      return;
    }

    var card = document.createElement("div");
    card.className = "cost-summary-strip";

    var header = document.createElement("div");
    header.className = "d-flex flex-wrap align-items-center justify-content-between gap-2 pb-2 mb-2 border-bottom";

    var leftHead = document.createElement("div");
    leftHead.className = "d-flex align-items-center gap-2 flex-wrap";
    var nameEl = document.createElement("strong");
    nameEl.className = "small";
    nameEl.textContent = summary.game_name;
    leftHead.appendChild(nameEl);

    var costTone = {
      paid: "text-bg-primary",
      free: "text-bg-success",
      unknown: "text-bg-secondary",
      none: "text-bg-secondary"
    }[summary.cost_state] || "text-bg-secondary";
    var costBadge = document.createElement("span");
    costBadge.className = "badge " + costTone;
    costBadge.textContent = t("coststate." + summary.cost_state);
    leftHead.appendChild(costBadge);

    var completeBadge = document.createElement("span");
    completeBadge.className = "badge " +
      (summary.records_complete ? "text-bg-success" : "text-bg-secondary");
    completeBadge.textContent = t(summary.records_complete ? "cost.complete" : "cost.incomplete");

    header.appendChild(leftHead);
    header.appendChild(completeBadge);
    card.appendChild(header);

    var metrics = document.createElement("div");
    metrics.className = "d-flex flex-wrap gap-3";

    function metric(labelKey, value, toneClass) {
      var div = document.createElement("div");
      div.className = "cost-metric small";
      var label = document.createElement("div");
      label.className = "text-muted";
      label.textContent = t(labelKey);
      var val = document.createElement("div");
      val.className = "fw-semibold tabular-nums " + (toneClass || "");
      val.textContent = value;
      div.appendChild(label);
      div.appendChild(val);
      return div;
    }

    metrics.appendChild(metric("cost.net_paid", money(summary.net_paid)));
    if (Number(summary.refunded_total) > 0) {
      metrics.appendChild(metric("cost.refunded", money(summary.refunded_total), "text-warning"));
    }
    metrics.appendChild(metric("cost.records", String(summary.record_count)));
    metrics.appendChild(metric(
      "cost.per_hour",
      summary.cost_per_hour === null ? "—" : money(summary.cost_per_hour),
      summary.cost_per_hour === null ? "text-muted" : "text-primary"
    ));

    card.appendChild(metrics);
    panel.appendChild(card);
  }

  function refreshCost() {
    if (!state.filterGame) {
      qs("cost-panel").innerHTML = "";
      return;
    }
    request("/api/games/" + state.filterGame + "/cost")
      .then(renderCost)
      .catch(function () { qs("cost-panel").innerHTML = ""; });
  }

  function refresh() {
    loadGames().then(loadPurchases).then(refreshCost).catch(function (err) {
      toast(t("msg.error") + ": " + err.message, true);
    });
  }

  function openEditor(item) {
    state.editingId = item ? item.purchase_id : null;
    qs("purchase-modal-title").textContent = t(
      item ? "purchases.edit_title" : "purchases.add_title"
    );
    qs("p-game-filter").value = "";
    var targetId = item ? String(item.game_id) : (state.filterGame ? String(state.filterGame) : "");
    populateGameSelect(qs("p-game"), state.games, {
      includeAll: false,
      keepValue: targetId || undefined,
      filterText: ""
    });
    qs("p-game").disabled = Boolean(item);
    qs("p-game-filter").classList.toggle("d-none", Boolean(item));

    qs("p-date").value = item && item.purchase_date ? item.purchase_date : "";
    qs("p-amount").value = item ? item.paid_amount : "";
    qs("p-type").value = item ? item.purchase_type : "base";
    qs("p-status").value = item ? item.status : "paid";
    qs("p-notes").value = item && item.notes ? item.notes : "";
    // New records default to marking the game's purchase records complete;
    // the user can clear it. Editing an existing record hides the option
    // because completeness is a per-game setting, changed in the library.
    qs("p-records").checked = true;
    qs("p-records").closest(".form-check").classList.toggle("d-none", Boolean(item));
    qs("purchase-error").classList.add("d-none");
    bootstrap.Modal.getOrCreateInstance(qs("purchase-modal")).show();
  }

  function save() {
    var payload = {
      game_id: parseInt(qs("p-game").value, 10),
      purchase_date: qs("p-date").value || null,
      paid_amount: qs("p-amount").value,
      purchase_type: qs("p-type").value,
      status: qs("p-status").value,
      notes: qs("p-notes").value.trim() || null
    };
    var isEdit = state.editingId !== null;
    var url = isEdit ? "/api/purchases/" + state.editingId : "/api/purchases";
    if (!isEdit) {
      // Sent with the insert so both writes share one transaction; the
      // checkbox is hidden while editing, since completeness is per game.
      payload.mark_records_complete = qs("p-records").checked;
    }

    request(url, {
      method: isEdit ? "PUT" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    })
      .then(function () {
        bootstrap.Modal.getOrCreateInstance(qs("purchase-modal")).hide();
        toast(t(isEdit ? "msg.purchase_updated" : "msg.purchase_created"), false);
        refresh();
      })
      .catch(function (err) {
        var box = qs("purchase-error");
        box.textContent = err.message;
        box.classList.remove("d-none");
      });
  }

  function remove(item) {
    window.uiCommon.confirmDialog(t("msg.confirm_purchase")).then(function (ok) {
      if (!ok) {
        return;
      }
      request("/api/purchases/" + item.purchase_id, { method: "DELETE" })
        .then(function () {
          toast(t("msg.purchase_deleted"), false);
          refresh();
        })
        .catch(function (err) {
          toast(t("msg.error") + ": " + err.message, true);
        });
    });
  }

  // --- import wizard -------------------------------------------------------

  function importModal() {
    return bootstrap.Modal.getOrCreateInstance(qs("import-modal"));
  }

  function showImportError(message) {
    var box = qs("import-error");
    box.textContent = message;
    box.classList.toggle("d-none", !message);
  }

  function setImportStep(step) {
    var isPreview = step === 2;
    qs("import-step-source").classList.toggle("d-none", isPreview);
    qs("import-source-bar").classList.toggle("d-none", !isPreview);
    qs("import-preview").classList.toggle("d-none", !isPreview);
    qs("import-submit").classList.toggle("d-none", !isPreview);

    var pill1 = qs("import-pill-1");
    var pill2 = qs("import-pill-2");
    pill1.classList.toggle("is-active", !isPreview);
    pill1.classList.toggle("is-done", isPreview);
    pill2.classList.toggle("is-active", isPreview);
  }

  function resetImport() {
    state.preview = null;
    state.rows = [];
    state.importFilter = "all";
    setImportStep(1);
    qs("import-table-body").innerHTML = "";
    qs("import-summary").innerHTML = "";
    qs("import-mark-all").checked = true;
    qs("import-mark-all").indeterminate = false;
    qs("import-file").value = "";
    qs("import-paste").value = "";
    showImportError("");
  }

  function openImport() {
    resetImport();
    importModal().show();
  }

  function collectSource() {
    var fileInput = qs("import-file");
    var hint = qs("import-hint").value || "auto";
    // 选择文件时优先使用文件，而非粘贴的文本。
    if (fileInput.files && fileInput.files.length) {
      var form = new FormData();
      form.append("file", fileInput.files[0]);
      form.append("source_hint", hint);
      return Promise.resolve({ form: form });
    }
    var content = qs("import-paste").value;
    if (!content.trim()) {
      return Promise.reject(new Error(t("import.need_selection")));
    }
    return Promise.resolve({ json: { content: content, source_hint: hint } });
  }

  // 先请求预检结果，再允许用户检查匹配和重复项。
  function parseImport() {
    var button = qs("import-parse");
    var label = button.textContent;
    showImportError("");
    button.disabled = true;
    button.textContent = t("import.parsing");
    collectSource()
      .then(function (source) {
        var options = source.form
          ? { method: "POST", body: source.form }
          : {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(source.json)
          };
        return request("/api/purchases/import/preview", options);
      })
      .then(function (body) {
        state.preview = body;
        state.importFilter = "all";
        state.rows = body.items.map(function (item) {
          return {
            raw: item,
            // The server decides the initial default: ready rows are checked,
            // duplicates and unbound/foreign rows are left for review.
            selected: Boolean(item.selected),
            gameId: item.matched_game_id,
            amount: item.paid_amount,
            date: item.purchase_date || "",
            type: item.purchase_type,
            status: item.status,
            notes: item.notes || "",
            markComplete: Boolean(item.mark_records_complete),
            orderTitle: item.order_title || null,
            orderIndex: item.order_index || 0,
            duplicate: false,
            duplicateSource: null,
            // Seed the baseline from the parse so the first recompute does not
            // treat every row as "just changed" and clear the server's
            // selection.
            wasDuplicate: Boolean(item.is_duplicate)
          };
        });
        qs("import-parsed-msg").textContent = t("import.parsed_banner", {
          n: body.summary.total_parsed
        });
        // Only edits from here on may alter the selection.
        renderImport();
        setImportStep(2);
      })
      .catch(function (err) {
        showImportError(err.message);
      })
      .then(function () {
        button.disabled = false;
        button.textContent = t("import.parse") || label;
      });
  }

  // Amounts stay as the exact text the user typed so validation can reject
  // more than two decimals instead of silently rounding them at submit.
  var AMOUNT_RE = /^\d+(\.\d{1,2})?$/;
  // The schema stores NUMERIC(10, 2) and services/purchase_service.py rejects
  // amounts >= 100000000, so the preview must not accept more than it can save.
  var MAX_AMOUNT = 100000000;

  function amountText(row) {
    return row.amount === null || row.amount === undefined
      ? "" : String(row.amount).trim();
  }

  function hasValidAmount(row) {
    var text = amountText(row);
    return AMOUNT_RE.test(text) && Number(text) < MAX_AMOUNT;
  }

  function canonicalAmount(text) {
    // Pad or trim to two decimals without floating point, so "46.5" and
    // "46.50" produce the same fingerprint and the same submitted value.
    var parts = String(text).trim().split(".");
    var whole = parts[0].replace(/^0+(?=\d)/, "");
    return (whole || "0") + "." + ((parts[1] || "") + "00").slice(0, 2);
  }

  function fingerprint(row) {
    // A foreign-currency row arrives with paid_amount = null, and
    // Number(null) is 0, which would wrongly look importable. Reject
    // empty, nullish or malformed values explicitly before converting.
    if (row.gameId === null || row.gameId === undefined || !hasValidAmount(row)) {
      return null;
    }
    return [
      Number(row.gameId),
      row.date || null,
      canonicalAmount(amountText(row)),
      row.type,
      row.status
    ].join("|");
  }

  // 编辑预检内容后重新判断重复项，避免提交过期判断。
  function recalcDuplicates() {
    if (!state.preview) {
      return;
    }
    var existing = {};
    (state.preview.existing_fingerprints || []).forEach(function (row) {
      existing[row.join("|")] = true;
    });
    // 数据库中已有的记录和本批次后续重复项都需要审查。
    var seen = {};
    state.rows.forEach(function (row) {
      row.duplicate = false;
      row.duplicateSource = null;
      var key = fingerprint(row);
      if (key === null) {
        return;
      }
      if (existing[key]) {
        row.duplicate = true;
        row.duplicateSource = "database";
        return;
      }
      if (seen[key]) {
        row.duplicate = true;
        row.duplicateSource = "batch";
        return;
      }
      seen[key] = true;
    });
    state.rows.forEach(function (row) {
      if (row.duplicate !== row.wasDuplicate) {
        // Either direction needs review: a row that just became a duplicate
        // must not stay silently checked, and a row freed from a false
        // duplicate stays unchecked until the user looks at it.
        row.selected = false;
      }
      row.wasDuplicate = row.duplicate;
    });
  }

  function eligible(row) {
    return row.gameId !== null && row.gameId !== undefined && fingerprint(row) !== null;
  }

  function recalcSelection() {
    // A row that is not importable cannot stay checked.
    state.rows.forEach(function (row) {
      if (!eligible(row)) {
        row.selected = false;
      }
    });
  }

  function syncMatchBadge(el, row) {
    // Binding a game resolves the "not in library" and "multiple candidates"
    // prompts, so this badge has to be part of the in-place refresh rather
    // than baked in at row creation.
    el.textContent = "";
    if (row.raw.match_status === "unmatched" && !row.gameId) {
      el.appendChild(badge(t("import.unmatched"), "text-bg-danger"));
    } else if (row.raw.match_status === "ambiguous" && !row.gameId) {
      el.appendChild(badge(t("import.ambiguous"), "text-bg-warning"));
    }
  }

  function rowMatchesFilter(row, filter) {
    if (filter === "ready") return row.selected;
    if (filter === "duplicate") return row.duplicate;
    if (filter === "unmatched") return row.gameId === null || row.gameId === undefined;
    if (filter === "foreign") return Boolean(row.raw.requires_cny_conversion) && !hasValidAmount(row);
    return true;
  }

  function syncRowVisuals() {
    // Duplicate flags and selection are recomputed for the whole batch, so
    // editing one row can change another; refresh every row's visuals in
    // place instead of rebuilding the table (which would drop input focus).
    var trs = qs("import-table-body").querySelectorAll("tr");
    for (var i = 0; i < trs.length && i < state.rows.length; i += 1) {
      var tr = trs[i];
      var row = state.rows[i];

      tr.classList.toggle("table-warning", row.duplicate);
      tr.classList.toggle("d-none", !rowMatchesFilter(row, state.importFilter));
      var dupBox = tr.querySelector(".import-dup-box");
      if (row.duplicate) {
        if (!dupBox) {
          dupBox = document.createElement("span");
          dupBox.className = "import-dup-box";
          dupBox.appendChild(badge(t("import.duplicate_badge"), "text-bg-warning"));
          var dupSource = document.createElement("span");
          dupSource.className = "import-dup-source";
          dupBox.appendChild(dupSource);
          dupBox.appendChild(document.createElement("br"));
          tr.querySelector(".import-raw-title").after(dupBox);
        }
        dupBox.querySelector(".import-dup-source").textContent =
          t("import.duplicate_" + row.duplicateSource);
      } else if (dupBox) {
        dupBox.remove();
      }

      var selectBox = tr.querySelector(".import-select-box");
      if (selectBox) {
        selectBox.disabled = !eligible(row);
        selectBox.checked = row.selected;
      }
      var completeBox = tr.querySelector(".import-complete-box");
      if (completeBox) {
        completeBox.checked = row.markComplete;
      }
      var matchBadge = tr.querySelector(".import-match-badge");
      if (matchBadge) {
        syncMatchBadge(matchBadge, row);
      }
      var amountInput = tr.querySelector("input[type=number]");
      var amountError = tr.querySelector(".invalid-feedback");
      // Flag only the amount field itself. Binding a game is tracked by the
      // unchecked/disabled checkbox, not by this message, so an unbound row
      // with a valid amount must not look like a format error. A blank cell is
      // "not yet filled" rather than malformed; badInput covers values the
      // number input cannot represent (12e, --5, 12.3.4) which read back as "".
      var badInput = Boolean(
        amountInput && amountInput.validity && amountInput.validity.badInput
      );
      var invalid = badInput ||
        (amountText(row) !== "" && !hasValidAmount(row));
      if (amountInput) {
        amountInput.classList.toggle("is-invalid", invalid);
      }
      if (amountError) {
        amountError.textContent = invalid ? t("import.amount_invalid") : "";
      }
    }
  }

  function renderImport() {
    if (!state.preview) {
      return;
    }
    // Full rebuild: only on first load and on language change, when every
    // option label and static badge has to be re-translated. Edits go through
    // refreshDerived() instead and never touch this path.
    var tbody = qs("import-table-body");
    tbody.innerHTML = "";
    state.rows.forEach(function (row) {
      tbody.appendChild(renderImportRow(row));
    });
    qs("import-parsed-msg").textContent = t("import.parsed_banner", {
      n: state.preview.summary.total_parsed
    });
    refreshDerived();
  }

  function refreshDerived() {
    // Every derived view depends on the whole batch (a duplicate, the selected
    // count, the master toggle), so recompute once and update in place. Row
    // inputs keep their focus and the table is never rebuilt for an edit.
    recalcDuplicates();
    recalcSelection();
    syncViews();
  }

  function syncViews() {
    // Bind the current state to the DOM without recomputing it, so handlers
    // that need to recompute at a specific point in their own logic can still
    // reuse the same in-place refresh.
    syncRowVisuals();
    updateMarkAll();
    renderSummary();
    updateSubmit();
  }

  function badge(text, className) {
    var span = document.createElement("span");
    span.className = "badge " + className + " me-1";
    span.textContent = text;
    return span;
  }

  function renderImportRow(row) {
    var tr = document.createElement("tr");
    // Row-level styling (warning background, duplicate badge, badge text) is
    // all applied by syncRowVisuals once the row is in the document.

    var checkCell = document.createElement("td");
    var checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.className = "form-check-input import-select-box";
    checkbox.checked = row.selected;
    checkbox.disabled = !eligible(row);
    checkbox.addEventListener("change", function () {
      row.selected = checkbox.checked;
      updateMarkAll();
      renderSummary();
      updateSubmit();
    });
    checkCell.appendChild(checkbox);
    tr.appendChild(checkCell);

    var rawCell = document.createElement("td");
    rawCell.className = "small";
    var title = document.createElement("div");
    title.className = "fw-semibold import-raw-title";
    title.textContent = row.raw.raw_title || "—";
    rawCell.appendChild(title);
    // The duplicate badge is added by syncRowVisuals, which runs right after
    // the row is inserted, so it is built in exactly one place.
    if (row.raw.requires_cny_conversion) {
      // An unrecognised currency is a distinct hazard from a foreign one we
      // can name: it must never be treated as CNY, so say so plainly.
      var currencyUnknown = row.raw.currency === "UNKNOWN";
      rawCell.appendChild(badge(
        currencyUnknown
          ? t("import.unknown_currency_badge")
          : t("import.foreign_badge", { currency: row.raw.currency }),
        currencyUnknown ? "text-bg-danger" : "text-bg-info"
      ));
      rawCell.appendChild(document.createTextNode(row.raw.raw_amount_text || ""));
      rawCell.appendChild(document.createElement("br"));
      var hint = document.createElement("span");
      hint.className = "text-muted";
      hint.textContent = t(
        currencyUnknown ? "import.unknown_currency_hint" : "import.convert_hint"
      );
      rawCell.appendChild(hint);
      rawCell.appendChild(document.createElement("br"));
    }
    if (row.raw.is_bundle_hint) {
      if (row.raw.purchase_type === "bundle") {
        rawCell.appendChild(badge(t("import.bundle_badge"), "text-bg-secondary"));
      } else {
        rawCell.appendChild(badge(t("import.order_split_badge"), "text-bg-secondary"));
        rawCell.appendChild(document.createTextNode(
          " · " + t("import.order_row", { n: row.orderIndex + 1 }) + " "
        ));
      }
    }
    if (row.orderTitle || row.raw.purchase_type === "bundle") {
      var order = document.createElement("div");
      order.className = "text-muted";
      order.textContent = t("import.order_total", {
        total: row.raw.raw_amount_text || "—",
        items: row.orderTitle || row.raw.notes || ""
      });
      rawCell.appendChild(order);
    }
    if (row.orderTitle) {
      var splitHint = document.createElement("div");
      splitHint.className = "text-muted";
      splitHint.textContent = t("import.order_hint");
      rawCell.appendChild(splitHint);
    }
    (row.raw.warnings || []).forEach(function (warning) {
      if (warning === "dlc_suspected") {
        rawCell.appendChild(badge(t("import.warn_dlc"), "text-bg-light"));
      } else if (warning === "amount_rounded") {
        rawCell.appendChild(badge(t("import.warn_rounded"), "text-bg-light"));
      } else if (warning === "unrecognised_date") {
        rawCell.appendChild(badge(t("import.warn_date"), "text-bg-light"));
      } else if (warning === "amount_unreadable") {
        rawCell.appendChild(badge(t("import.warn_unreadable"), "text-bg-light"));
      }
    });
    var notes = document.createElement("input");
    notes.type = "text";
    notes.className = "form-control form-control-sm mt-1";
    notes.placeholder = t("import.notes");
    notes.value = row.notes;
    notes.maxLength = 500;
    notes.addEventListener("input", function () { row.notes = notes.value; });
    rawCell.appendChild(notes);
    tr.appendChild(rawCell);

    var gameCell = document.createElement("td");
    var select = document.createElement("select");
    select.className = "form-select form-select-sm";
    var skip = document.createElement("option");
    skip.value = "";
    skip.textContent = t("import.skip_row");
    select.appendChild(skip);
    (state.preview.games || []).forEach(function (game) {
      var option = document.createElement("option");
      option.value = String(game.game_id);
      option.textContent = game.game_name +
        (game.is_hidden ? " " + t("purchases.hidden_tag") : "");
      select.appendChild(option);
    });
    select.value = row.gameId === null || row.gameId === undefined
      ? "" : String(row.gameId);
    select.addEventListener("change", function () {
      var wasSelected = row.selected;
      row.gameId = select.value ? parseInt(select.value, 10) : null;
      recalcDuplicates();
      recalcSelection();
      if (!wasSelected && eligible(row) && !row.duplicate) {
        // Binding a game is the moment a blocked row becomes importable, so
        // select it for the user to confirm, matching the amount input.
        row.selected = true;
      }
      syncViews();
    });
    gameCell.appendChild(select);
    var matchBadge = document.createElement("span");
    matchBadge.className = "import-match-badge";
    gameCell.appendChild(matchBadge);
    tr.appendChild(gameCell);

    var dateCell = document.createElement("td");
    var date = document.createElement("input");
    date.type = "date";
    date.className = "form-control form-control-sm";
    date.value = row.date || "";
    date.addEventListener("change", function () {
      row.date = date.value;
      refreshDerived();
    });
    dateCell.appendChild(date);
    tr.appendChild(dateCell);

    var amountCell = document.createElement("td");
    var amount = document.createElement("input");
    amount.type = "number";
    amount.min = "0";
    amount.step = "0.01";
    amount.className = "form-control form-control-sm";
    amount.value = amountText(row);
    if (row.raw.requires_cny_conversion) {
      amount.classList.add("border-info");
    }
    var amountError = document.createElement("div");
    amountError.className = "invalid-feedback";
    amount.addEventListener("input", function () {
      var wasSelected = row.selected;
      row.amount = amount.value;
      recalcDuplicates();
      recalcSelection();
      if (!wasSelected && eligible(row) && !row.duplicate) {
        // Filling in a missing CNY amount is the moment a blocked row
        // becomes importable, so select it for the user to confirm.
        row.selected = true;
      }
      syncViews();
    });
    amountCell.appendChild(amount);
    amountCell.appendChild(amountError);
    tr.appendChild(amountCell);

    var typeCell = document.createElement("td");
    var type = document.createElement("select");
    type.className = "form-select form-select-sm";
    var typeOptions = [
      ["base", "ptype.base"], ["dlc", "ptype.dlc"], ["bundle", "ptype.bundle"]
    ];
    typeOptions.forEach(function (pair) {
      var option = document.createElement("option");
      option.value = pair[0];
      option.textContent = t(pair[1]);
      type.appendChild(option);
    });
    type.value = row.type;
    type.addEventListener("change", function () {
      row.type = type.value;
      refreshDerived();
    });
    typeCell.appendChild(type);
    tr.appendChild(typeCell);

    var statusCell = document.createElement("td");
    var status = document.createElement("select");
    status.className = "form-select form-select-sm";
    [["paid", "pstatus.paid"], ["refunded", "pstatus.refunded"]].forEach(function (pair) {
      var option = document.createElement("option");
      option.value = pair[0];
      option.textContent = t(pair[1]);
      status.appendChild(option);
    });
    status.value = row.status;
    status.addEventListener("change", function () {
      row.status = status.value;
      refreshDerived();
    });
    statusCell.appendChild(status);
    tr.appendChild(statusCell);

    var completeCell = document.createElement("td");
    var complete = document.createElement("input");
    complete.type = "checkbox";
    complete.className = "form-check-input import-complete-box";
    complete.checked = row.markComplete;
    complete.addEventListener("change", function () {
      row.markComplete = complete.checked;
      updateMarkAll();
    });
    completeCell.appendChild(complete);
    tr.appendChild(completeCell);

    return tr;
  }

  function renderSummary() {
    var preview = state.preview;
    if (!preview) {
      return;
    }
    var summary = preview.summary;
    var selected = state.rows.filter(function (row) { return row.selected; }).length;
    var duplicates = state.rows.filter(function (row) { return row.duplicate; }).length;
    var unmatched = state.rows.filter(function (row) {
      return row.gameId === null || row.gameId === undefined;
    }).length;
    var foreignPending = state.rows.filter(function (row) {
      return Boolean(row.raw.requires_cny_conversion) && !hasValidAmount(row);
    }).length;
    var skipped = preview.skipped_reasons || {};

    var box = qs("import-summary");
    box.innerHTML = "";

    function chip(filterKey, text, toneClass) {
      var btn = document.createElement("button");
      btn.type = "button";
      var active = state.importFilter === filterKey;
      btn.className = "btn btn-sm import-filter-chip " + toneClass + (active ? " active" : "");
      btn.textContent = text;
      btn.addEventListener("click", function () {
        state.importFilter = filterKey;
        syncViews();
      });
      return btn;
    }

    box.appendChild(chip("all", t("import.filter_all", { n: summary.total_parsed }), "btn-outline-secondary"));
    box.appendChild(chip("ready", t("import.filter_ready", { n: selected }), "btn-outline-success"));
    if (duplicates > 0) {
      box.appendChild(chip("duplicate", t("import.filter_duplicate", { n: duplicates }), "btn-outline-warning"));
    }
    if (unmatched > 0) {
      box.appendChild(chip("unmatched", t("import.filter_unmatched", { n: unmatched }), "btn-outline-danger"));
    }
    if (foreignPending > 0) {
      box.appendChild(chip("foreign", t("import.filter_foreign", { n: foreignPending }), "btn-outline-info"));
    }

    if (summary.skipped_non_game_count > 0) {
      var skippedNote = document.createElement("span");
      skippedNote.className = "small text-muted ms-auto";
      skippedNote.textContent = t("import.summary_skipped", { n: summary.skipped_non_game_count }) +
        " (" + t("import.skipped_detail", {
          wallet: skipped.wallet_funding || 0,
          market: skipped.community_market || 0
        }) + ")";
      box.appendChild(skippedNote);
    }
  }

  function updateSubmit() {
    var button = qs("import-submit");
    var selected = state.rows.filter(function (row) { return row.selected; }).length;
    button.textContent = t("import.submit", { n: selected });
    button.disabled = selected === 0;
  }

  // The master "mark complete" box mirrors the rows: it is checked only while
  // every row is marked, and clearing or ticking it drives the whole column.
  function updateMarkAll() {
    var master = qs("import-mark-all");
    var all = state.rows.length > 0 && state.rows.every(function (row) {
      return row.markComplete;
    });
    master.checked = all;
    master.indeterminate = !all && state.rows.some(function (row) {
      return row.markComplete;
    });
  }

  function selectAll(value) {
    state.rows.forEach(function (row) {
      // Duplicates are review-only: "select all" must not silently re-check
      // rows the parse flagged as suspicious.
      row.selected = value && eligible(row) && !row.duplicate;
    });
    refreshDerived();
  }

  function toggleMarkAll() {
    var value = qs("import-mark-all").checked;
    state.rows.forEach(function (row) { row.markComplete = value; });
    refreshDerived();
  }

  // 提交当前选中的有效记录，由后端再次校验并事务写入。
  function submitImport() {
    var chosen = state.rows.filter(function (row) { return row.selected; });
    if (!chosen.length) {
      showImportError(t("import.need_selection"));
      return;
    }
    var items = [];
    for (var i = 0; i < chosen.length; i += 1) {
      var row = chosen[i];
      if (row.gameId === null || row.gameId === undefined) {
        showImportError(t("import.need_game"));
        return;
      }
      if (fingerprint(row) === null) {
        // A blank amount is "not yet filled"; a filled but malformed one is a
        // format error, so the message has to tell the two apart.
        showImportError(t(
          amountText(row) === "" ? "import.need_amount" : "import.amount_invalid"
        ));
        syncRowVisuals();
        return;
      }
      items.push({
        game_id: row.gameId,
        purchase_date: row.date || null,
        // Already validated and normalised to two decimals without any
        // floating-point rounding.
        paid_amount: canonicalAmount(amountText(row)),
        purchase_type: row.type,
        status: row.status,
        notes: row.notes.trim() || null,
        mark_records_complete: Boolean(row.markComplete)
      });
    }

    var button = qs("import-submit");
    button.disabled = true;
    button.textContent = t("import.submitting");
    request("/api/purchases/import/commit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ items: items })
    })
      .then(function (body) {
        importModal().hide();
        resetImport();
        var acqCount = Number(body.updated_acquisition_count || 0);
        toast(
          acqCount > 0
            ? t("import.done_with_acquisition", { n: body.imported_count, m: acqCount })
            : t("import.done", { n: body.imported_count }),
          false
        );
        refresh();
      })
      .catch(function (err) {
        showImportError(err.message);
        updateSubmit();
      });
  }

  document.addEventListener("DOMContentLoaded", function () {
    qs("game-filter-input").addEventListener("input", function () {
      populateGameSelect(qs("game-select"), state.games, {
        includeAll: true,
        keepValue: state.filterGame || "",
        filterText: qs("game-filter-input").value
      });
    });
    qs("p-game-filter").addEventListener("input", function () {
      var select = qs("p-game");
      populateGameSelect(select, state.games, {
        includeAll: false,
        keepValue: select.value,
        filterText: qs("p-game-filter").value
      });
    });
    qs("game-select").addEventListener("change", function () {
      state.filterGame = qs("game-select").value || null;
      loadPurchases().then(refreshCost);
    });
    qs("add-purchase").addEventListener("click", function () { openEditor(null); });
    qs("purchase-save").addEventListener("click", save);
    qs("import-purchases").addEventListener("click", openImport);
    qs("import-parse").addEventListener("click", parseImport);
    qs("import-back-step").addEventListener("click", function () { setImportStep(1); });
    qs("import-submit").addEventListener("click", submitImport);
    qs("import-select-all").addEventListener("click", function () { selectAll(true); });
    qs("import-select-none").addEventListener("click", function () { selectAll(false); });
    qs("import-mark-all").addEventListener("change", toggleMarkAll);
    document.addEventListener("languagechange", function () {
      refresh();
      if (state.preview) {
        renderImport();
      }
    });
    refresh();
  });
})();

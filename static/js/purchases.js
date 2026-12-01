/* Purchases page: list, filter by game, create/edit/delete, cost summary. */
(function () {
  "use strict";

  var state = { games: [], editingId: null, filterGame: null, preview: null };

  var PAGE_SIZE = 200;

  function t(key, vars) {
    return window.i18n.t(key, vars);
  }

  function qs(id) {
    return document.getElementById(id);
  }

  function toast(message, isError) {
    var box = qs("toast-box");
    var el = document.createElement("div");
    el.className = "toast align-items-center text-white border-0 mb-2 " +
      (isError ? "bg-danger" : "bg-success");
    el.innerHTML =
      '<div class="d-flex"><div class="toast-body"></div>' +
      '<button type="button" class="btn-close btn-close-white me-2 m-auto" ' +
      'data-bs-dismiss="toast"></button></div>';
    el.querySelector(".toast-body").textContent = message;
    box.appendChild(el);
    new bootstrap.Toast(el, { delay: 3000 }).show();
    el.addEventListener("hidden.bs.toast", function () { el.remove(); });
  }

  function request(url, options) {
    return fetch(url, options).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (body) {
        if (!response.ok) {
          throw new Error(body && body.error ? body.error : ("HTTP " + response.status));
        }
        return body;
      });
    });
  }

  function money(value) {
    return "¥" + Number(value).toFixed(2);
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
      var options = state.games.map(function (game) {
        var option = document.createElement("option");
        option.value = String(game.game_id);
        option.textContent = game.game_name +
          (game.is_hidden ? " " + t("purchases.hidden_tag") : "");
        return option;
      });

      var select = qs("game-select");
      var keep = select.value;
      select.innerHTML = "";
      var all = document.createElement("option");
      all.value = "";
      all.textContent = t("purchases.all_games");
      select.appendChild(all);
      options.forEach(function (o) { select.appendChild(o.cloneNode(true)); });
      select.value = keep;

      var modalSelect = qs("p-game");
      modalSelect.innerHTML = "";
      options.forEach(function (o) { modalSelect.appendChild(o); });
    });
  }

  function loadPurchases() {
    var url = "/api/purchases";
    if (state.filterGame) {
      url += "?game_id=" + encodeURIComponent(state.filterGame);
    }
    return request(url).then(function (body) {
      render(body.items);
    });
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
      var tr = document.createElement("tr");

      var gameCell = document.createElement("td");
      gameCell.textContent = item.game_name;
      tr.appendChild(gameCell);

      var dateCell = document.createElement("td");
      dateCell.textContent = item.purchase_date || "—";
      tr.appendChild(dateCell);

      var amountCell = document.createElement("td");
      amountCell.className = "text-end";
      amountCell.textContent = money(item.paid_amount);
      tr.appendChild(amountCell);

      var typeCell = document.createElement("td");
      typeCell.textContent = t("ptype." + item.purchase_type);
      tr.appendChild(typeCell);

      var statusCell = document.createElement("td");
      var badge = document.createElement("span");
      badge.className = "badge " +
        (item.status === "refunded" ? "text-bg-warning" : "text-bg-success");
      badge.textContent = t("pstatus." + item.status);
      statusCell.appendChild(badge);
      tr.appendChild(statusCell);

      var notesCell = document.createElement("td");
      notesCell.className = "text-muted small";
      notesCell.textContent = item.notes || "—";
      tr.appendChild(notesCell);

      var actions = document.createElement("td");
      actions.className = "text-nowrap";
      var edit = document.createElement("button");
      edit.type = "button";
      edit.className = "btn btn-sm btn-outline-primary me-1";
      edit.textContent = t("btn.edit");
      edit.addEventListener("click", function () { openEditor(item); });
      actions.appendChild(edit);
      var del = document.createElement("button");
      del.type = "button";
      del.className = "btn btn-sm btn-outline-danger";
      del.textContent = t("btn.delete");
      del.addEventListener("click", function () { remove(item); });
      actions.appendChild(del);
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
    var wrapper = document.createElement("div");
    wrapper.className = "d-flex flex-wrap gap-3 align-items-center";

    function item(labelKey, value, toneClass) {
      var div = document.createElement("div");
      div.className = "small";
      var label = document.createElement("div");
      label.className = "text-muted";
      label.textContent = t(labelKey);
      var val = document.createElement("div");
      val.className = "fw-semibold " + (toneClass || "");
      val.textContent = value;
      div.appendChild(label);
      div.appendChild(val);
      return div;
    }

    wrapper.appendChild(item("coststate." + summary.cost_state, "", ""));
    wrapper.appendChild(item("cost.net_paid", money(summary.net_paid)));
    if (Number(summary.refunded_total) > 0) {
      wrapper.appendChild(item("cost.refunded", money(summary.refunded_total)));
    }
    wrapper.appendChild(item("cost.records", String(summary.record_count)));
    wrapper.appendChild(item(
      "cost.per_hour",
      summary.cost_per_hour === null ? "—" : money(summary.cost_per_hour)
    ));

    var stateDiv = document.createElement("div");
    stateDiv.className = "ms-auto";
    var stateBadge = document.createElement("span");
    stateBadge.className = "badge " +
      (summary.records_complete ? "text-bg-success" : "text-bg-secondary");
    stateBadge.textContent = t(summary.records_complete ? "cost.complete" : "cost.incomplete");
    stateDiv.appendChild(stateBadge);
    wrapper.appendChild(stateDiv);

    var label = document.createElement("div");
    label.className = "small text-muted mt-1";
    label.textContent = summary.game_name + " · "
      + t("coststate." + summary.cost_state);
    wrapper.appendChild(label);

    panel.appendChild(wrapper);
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
    if (item) {
      qs("p-game").value = String(item.game_id);
    } else if (state.filterGame) {
      qs("p-game").value = String(state.filterGame);
    }
    qs("p-game").disabled = Boolean(item);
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
    if (!window.confirm(t("msg.confirm_purchase"))) {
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

  function resetImport() {
    state.preview = null;
    qs("import-preview").classList.add("d-none");
    qs("import-submit").classList.add("d-none");
    qs("import-table-body").innerHTML = "";
    qs("import-summary").textContent = "";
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
        // Only edits from here on may alter the selection.
        renderImport();
        qs("import-preview").classList.remove("d-none");
        qs("import-submit").classList.remove("d-none");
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

  function recalcDuplicates() {
    if (!state.preview) {
      return;
    }
    var existing = {};
    (state.preview.existing_fingerprints || []).forEach(function (row) {
      existing[row.join("|")] = true;
    });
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

  function syncRowVisuals() {
    // Duplicate flags and selection are recomputed for the whole batch, so
    // editing one row can change another; refresh every row's visuals in
    // place instead of rebuilding the table (which would drop input focus).
    var trs = qs("import-table-body").querySelectorAll("tr");
    for (var i = 0; i < trs.length && i < state.rows.length; i += 1) {
      var tr = trs[i];
      var row = state.rows[i];

      tr.classList.toggle("table-warning", row.duplicate);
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
    // Counts reflect what is on screen right now: binding a game, filling in a
    // conversion or splitting a duplicate changes them immediately.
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
    var parts = [
      t("import.summary_total", { n: summary.total_parsed }),
      t("import.summary_ready", { n: selected }),
      t("import.summary_duplicate", { n: duplicates }),
      t("import.summary_unmatched", { n: unmatched }),
      t("import.summary_foreign", { n: foreignPending }),
      t("import.summary_skipped", { n: summary.skipped_non_game_count }),
      t("import.skipped_detail", {
        wallet: skipped.wallet_funding || 0,
        market: skipped.community_market || 0
      })
    ];
    if (summary.source_rows && summary.source_rows !== summary.total_parsed) {
      // Multi-game orders produce more import rows than source lines.
      parts.push(t("import.summary_rows", { n: summary.source_rows }));
    }
    qs("import-summary").textContent = parts.join(" · ");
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
        toast(t("import.done", { n: body.imported_count }), false);
        refresh();
      })
      .catch(function (err) {
        showImportError(err.message);
        updateSubmit();
      });
  }

  document.addEventListener("DOMContentLoaded", function () {
    qs("game-select").addEventListener("change", function () {
      state.filterGame = qs("game-select").value || null;
      loadPurchases().then(refreshCost);
    });
    qs("add-purchase").addEventListener("click", function () { openEditor(null); });
    qs("purchase-save").addEventListener("click", save);
    qs("import-purchases").addEventListener("click", openImport);
    qs("import-parse").addEventListener("click", parseImport);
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

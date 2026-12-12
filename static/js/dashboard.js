// 加载总览指标并展示最近同步状态。
/* Dashboard KPI tiles and recent Steam sync history timeline. */
(function () {
  "use strict";

  function t(key, vars) {
    return window.i18n.t(key, vars);
  }

  function qs(id) {
    return document.getElementById(id);
  }

  function get(url) {
    return window.uiCommon.request(url);
  }

  function tile(opts) {
    var col = document.createElement("div");
    col.className = "col-12 col-sm-6 col-lg-3";

    var card = document.createElement("div");
    card.className = "card kpi-card h-100 " + (opts.toneClass || "kpi-tone-blue");

    var body = document.createElement("div");
    body.className = "card-body d-flex flex-column";

    var head = document.createElement("div");
    head.className = "d-flex justify-content-between align-items-start gap-2 mb-2";

    var label = document.createElement("div");
    label.className = "text-muted small fw-medium";
    label.textContent = t(opts.labelKey);
    head.appendChild(label);

    if (opts.icon) {
      var badge = document.createElement("div");
      badge.className = "kpi-icon-badge";
      var svg = window.uiCommon.createIcon(opts.icon, 17);
      if (svg) badge.appendChild(svg);
      head.appendChild(badge);
    }

    var val = document.createElement("div");
    val.className = "fs-3 fw-bold tabular-nums mb-1";
    val.textContent = opts.value;

    body.appendChild(head);
    body.appendChild(val);

    if (typeof opts.progress === "number") {
      var wrap = document.createElement("div");
      wrap.className = "progress mt-1 mb-2";
      wrap.style.height = "5px";
      var bar = document.createElement("div");
      bar.className = "progress-bar " + (opts.barClass || "");
      bar.style.width = Math.max(0, Math.min(100, opts.progress)).toFixed(1) + "%";
      wrap.appendChild(bar);
      body.appendChild(wrap);
    }

    if (opts.hint) {
      var hintEl = document.createElement("div");
      hintEl.className = "small text-muted mt-auto";
      hintEl.textContent = opts.hint;
      body.appendChild(hintEl);
    }

    if (opts.linkHref && opts.linkText) {
      var link = document.createElement("a");
      link.href = opts.linkHref;
      link.className = "small text-decoration-none mt-1 d-inline-flex align-items-center gap-1";
      link.textContent = opts.linkText;
      var arrow = window.uiCommon.createIcon("arrow-right", 12);
      if (arrow) link.appendChild(arrow);
      body.appendChild(link);
    }

    card.appendChild(body);
    col.appendChild(card);
    return col;
  }

  function percent(value) {
    return value === null || value === undefined ? "—" : value.toFixed(1) + "%";
  }

  // The API sends ISO 8601 timestamps (with timezone offset, or naive UTC as
  // fallback). Format in the browser's local timezone for the active locale.
  function formatTime(value) {
    if (!value) {
      return "";
    }
    var hasZone = /(Z|[+-]\d{2}:?\d{2})$/.test(value);
    var date = new Date(hasZone ? value : value + "Z");
    if (isNaN(date.getTime())) {
      return String(value);
    }
    return new Intl.DateTimeFormat(window.i18n.getLang(), {
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hourCycle: "h23"
    }).format(date);
  }

  function renderKpis(ov) {
    var row = qs("kpi-row");
    row.innerHTML = "";
    var totalHours = ov.total_minutes / 60;
    var avgHours = ov.total_games > 0 ? (totalHours / ov.total_games).toFixed(1) : "0.0";
    var completeGames = Math.max(0, ov.total_games - (ov.incomplete_cost_games || 0));
    var completePct = ov.total_games > 0 ? (completeGames * 100 / ov.total_games) : null;

    row.appendChild(tile({
      labelKey: "dash.total_games",
      value: String(ov.total_games),
      icon: "gamepad",
      toneClass: "kpi-tone-blue",
      hint: ov.hidden_games ? "+ " + ov.hidden_games + " " + t("form.hidden") : null
    }));

    row.appendChild(tile({
      labelKey: "dash.total_hours",
      value: totalHours.toFixed(1) + " " + t("chart.hours"),
      icon: "clock",
      toneClass: "kpi-tone-cyan",
      hint: ov.total_games > 0 ? t("dash.avg_hours", { hours: avgHours }) : null
    }));

    row.appendChild(tile({
      labelKey: "dash.known_spend",
      value: "¥" + ov.known_spend,
      icon: "wallet",
      toneClass: "kpi-tone-green",
      progress: completePct,
      barClass: "bg-success",
      hint: ov.total_games > 0
        ? t("dash.completeness_hint", { complete: completeGames, total: ov.total_games })
        : null,
      linkHref: ov.incomplete_cost_games ? "/purchases" : null,
      linkText: ov.incomplete_cost_games ? t("dash.fix_incomplete") : null
    }));

    row.appendChild(tile({
      labelKey: "dash.unstarted_rate",
      value: percent(ov.unstarted_rate),
      icon: "warning",
      toneClass: "kpi-tone-amber",
      progress: ov.unstarted_rate === null ? undefined : ov.unstarted_rate,
      barClass: "bg-warning",
      hint: t("dash.unstarted_hint", {
        unstarted: ov.unstarted_count,
        total: ov.total_games
      })
    }));
  }

  function syncBadge(status) {
    var badge = document.createElement("span");
    var tone = status === "success" ? "text-bg-success"
      : status === "failed" ? "text-bg-danger" : "text-bg-secondary";
    badge.className = "badge " + tone;
    badge.textContent = t("dash.sync_" + status);
    return badge;
  }

  function renderSync(logs) {
    var panel = qs("sync-panel");
    panel.innerHTML = "";
    if (!logs.length) {
      var empty = document.createElement("div");
      empty.className = "text-muted small py-2";
      empty.textContent = t("dash.sync_never");
      panel.appendChild(empty);
      return;
    }

    var latest = logs[0];
    var summary = document.createElement("div");
    summary.className = "cost-summary-strip mb-3";

    var topRow = document.createElement("div");
    topRow.className = "d-flex align-items-center justify-content-between flex-wrap gap-2";

    var left = document.createElement("div");
    left.className = "d-flex align-items-center gap-2";
    var latestLabel = document.createElement("span");
    latestLabel.className = "small fw-semibold";
    latestLabel.textContent = t("dash.sync_latest");
    left.appendChild(latestLabel);
    left.appendChild(syncBadge(latest.status));

    var right = document.createElement("div");
    right.className = "small text-muted tabular-nums";
    right.textContent = formatTime(latest.sync_finished_at || latest.sync_started_at) +
      " · " + latest.fetched_count + " " + t("ana.games");

    topRow.appendChild(left);
    topRow.appendChild(right);
    summary.appendChild(topRow);

    if (latest.message) {
      var msg = document.createElement("div");
      msg.className = "small text-danger mt-2";
      msg.textContent = latest.message;
      summary.appendChild(msg);
    }
    panel.appendChild(summary);

    if (logs.length > 1) {
      var list = document.createElement("div");
      logs.slice(1).forEach(function (entry) {
        var row = document.createElement("div");
        row.className = "sync-history-item";

        var rowLeft = document.createElement("div");
        rowLeft.className = "d-flex align-items-center gap-2 min-w-0";
        rowLeft.appendChild(syncBadge(entry.status));
        var timeEl = document.createElement("span");
        timeEl.className = "text-muted tabular-nums";
        timeEl.textContent = formatTime(entry.sync_finished_at || entry.sync_started_at);
        rowLeft.appendChild(timeEl);

        var rowRight = document.createElement("span");
        rowRight.className = "text-muted tabular-nums text-nowrap";
        rowRight.textContent = entry.fetched_count + " " + t("ana.games");

        row.appendChild(rowLeft);
        row.appendChild(rowRight);
        list.appendChild(row);
      });
      panel.appendChild(list);
    }
  }

  function refresh() {
    get("/api/stats/overview").then(renderKpis).catch(function () {
      qs("kpi-row").innerHTML = "";
    });
    get("/api/steam/sync-logs?limit=5").then(function (body) {
      renderSync(body.items || []);
    }).catch(function () { renderSync([]); });
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.addEventListener("languagechange", refresh);
    refresh();
  });
})();

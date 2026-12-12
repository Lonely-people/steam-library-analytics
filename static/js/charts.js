// 加载统计数据并按当前语言和主题渲染图表。
/* Analytics charts. All numbers come from the stats API; only formatting,
 * theme palettes and labels live here, so the display language never alters data. */
(function () {
  "use strict";

  var charts = {};
  var cache = { genres: null, costs: null, yearly: null };
  var zeroCostExpanded = false;

  function t(key, vars) {
    return window.i18n.t(key, vars);
  }

  function qs(id) {
    return document.getElementById(id);
  }

  function get(url) {
    return window.uiCommon.request(url);
  }

  function themeTokens() {
    var dark = window.theme && window.theme.getTheme() === "dark";
    if (dark) {
      return {
        dark: true,
        text: "#dbe6f0",
        muted: "#8f98a0",
        splitLine: "rgba(102, 192, 244, 0.14)",
        cardBg: "#16202d",
        tooltipBg: "rgba(15, 23, 34, 0.96)",
        tooltipBorder: "rgba(102, 192, 244, 0.35)",
        palette: ["#66c0f4", "#38bdf8", "#a4d007", "#f59e0b", "#a78bfa", "#f472b6", "#2dd4bf", "#94a3b8"],
        barCostStart: "#3b82f6",
        barCostEnd: "#66c0f4",
        barIdleStart: "#dc2626",
        barIdleEnd: "#f97316",
        lineColor: "#66c0f4",
        areaTop: "rgba(102, 192, 244, 0.34)",
        areaBottom: "rgba(102, 192, 244, 0.02)"
      };
    }
    return {
      dark: false,
      text: "#1e293b",
      muted: "#64748b",
      splitLine: "rgba(15, 23, 42, 0.08)",
      cardBg: "#ffffff",
      tooltipBg: "rgba(255, 255, 255, 0.98)",
      tooltipBorder: "rgba(15, 23, 42, 0.12)",
      palette: ["#1a73e8", "#0ea5e9", "#10b981", "#f59e0b", "#8b5cf6", "#ec4899", "#14b8a6", "#64748b"],
      barCostStart: "#1a73e8",
      barCostEnd: "#38bdf8",
      barIdleStart: "#dc3545",
      barIdleEnd: "#fb7185",
      lineColor: "#1a73e8",
      areaTop: "rgba(26, 115, 232, 0.24)",
      areaBottom: "rgba(26, 115, 232, 0.01)"
    };
  }

  function tooltipStyle(tk) {
    return {
      backgroundColor: tk.tooltipBg,
      borderColor: tk.tooltipBorder,
      borderWidth: 1,
      textStyle: { color: tk.text, fontSize: 12 }
    };
  }

  function mount(id) {
    var el = qs(id);
    if (!charts[id]) {
      charts[id] = echarts.init(el);
    }
    return charts[id];
  }

  function setBarHeight(id, count) {
    var el = qs(id);
    var next = count > 10 ? Math.min(620, count * 28 + 68) : 320;
    el.style.height = next + "px";
    if (charts[id]) {
      charts[id].resize();
    }
  }

  function emptyOption() {
    var tk = themeTokens();
    return {
      title: {
        text: t("ana.no_data"),
        left: "center",
        top: "middle",
        textStyle: { color: tk.muted, fontSize: 14, fontWeight: "normal" }
      }
    };
  }

  function formatHours(minutes) {
    return (minutes / 60).toFixed(1) + " " + t("chart.hours");
  }

  function renderGenres(items) {
    var chart = mount("genre-chart");
    var tk = themeTokens();
    // Drop zero-minute buckets (e.g. an uncategorised game never launched);
    // they add legend noise without carrying information.
    var visible = items.filter(function (item) { return item.minutes > 0; });
    if (!visible.length) {
      chart.setOption(emptyOption(), true);
      return;
    }
    var totalMinutes = visible.reduce(function (sum, item) { return sum + item.minutes; }, 0);
    var data = visible.map(function (item) {
      var name = item.genre_id === 0
        ? t("ana.uncategorised")
        : (window.i18n.getLang() === "en" ? item.name_en : item.name_zh) || item.name_zh;
      return { name: name, value: item.minutes };
    });

    chart.setOption({
      color: tk.palette,
      title: {
        text: (totalMinutes / 60).toFixed(1) + " " + t("chart.hours"),
        subtext: t("ana.total_playtime"),
        left: "center",
        top: "39%",
        textStyle: { color: tk.text, fontSize: 16, fontWeight: 700 },
        subtextStyle: { color: tk.muted, fontSize: 11 }
      },
      tooltip: Object.assign({
        trigger: "item",
        formatter: function (p) {
          return "<strong>" + p.name + "</strong><br/>" +
            formatHours(p.value) + " (" + p.percent + "%)";
        }
      }, tooltipStyle(tk)),
      legend: {
        bottom: 0,
        type: "scroll",
        textStyle: { color: tk.text },
        pageTextStyle: { color: tk.muted }
      },
      series: [{
        type: "pie",
        radius: ["44%", "70%"],
        center: ["50%", "44%"],
        avoidLabelOverlap: true,
        itemStyle: {
          borderRadius: 6,
          borderColor: tk.cardBg,
          borderWidth: 2
        },
        data: data,
        label: {
          show: visible.length <= 10,
          color: tk.text,
          formatter: "{b}: {d}%"
        }
      }]
    }, true);
  }

  function renderCost(payload) {
    var tk = themeTokens();
    var allItems = payload.ranked || [];
    var limit = qs("cost-limit").value;
    var items = limit === "all" ? allItems : allItems.slice(0, 10);
    setBarHeight("cost-chart", items.length);
    var chart = mount("cost-chart");
    if (!items.length) {
      chart.setOption(emptyOption(), true);
      return;
    }
    // Horizontal bar: reverse so the top item appears at the top.
    var rows = items.slice().reverse();
    chart.setOption({
      tooltip: Object.assign({
        trigger: "axis",
        axisPointer: { type: "shadow" },
        formatter: function (params) {
          var p = params[0];
          var row = rows[p.dataIndex];
          return "<strong>" + row.game_name + "</strong><br/>" +
            t("ana.per_hour") + ": ¥" + Number(p.value).toFixed(2) + "<br/>" +
            t("ana.net_paid") + ": ¥" + Number(row.net_paid).toFixed(2) + "<br/>" +
            t("ana.total_playtime") + ": " + formatHours(row.play_minutes) +
            " (" + row.play_minutes + " " + t("ana.minutes") + ")";
        }
      }, tooltipStyle(tk)),
      grid: { left: 8, right: 36, top: 12, bottom: 28, containLabel: true },
      xAxis: {
        type: "value",
        name: t("ana.per_hour"),
        nameLocation: "middle",
        nameGap: 24,
        nameTextStyle: { color: tk.muted },
        axisLabel: { color: tk.muted },
        splitLine: { lineStyle: { color: tk.splitLine, type: "dashed" } }
      },
      yAxis: {
        type: "category",
        data: rows.map(function (r) { return r.game_name; }),
        axisLine: { lineStyle: { color: tk.splitLine } },
        axisLabel: { width: 140, overflow: "truncate", color: tk.text }
      },
      series: [{
        type: "bar",
        barMaxWidth: 22,
        data: rows.map(function (r) { return Number(r.cost_per_hour); }),
        itemStyle: {
          borderRadius: [0, 6, 6, 0],
          color: new echarts.graphic.LinearGradient(0, 0, 1, 0, [
            { offset: 0, color: tk.barCostStart },
            { offset: 1, color: tk.barCostEnd }
          ])
        },
        label: {
          show: true,
          position: "right",
          color: tk.text,
          formatter: function (p) { return "¥" + Number(p.value).toFixed(2); }
        }
      }]
    }, true);
  }

  function renderIdle(payload) {
    var tk = themeTokens();
    qs("idle-total").textContent = "¥" + Number(payload.idle_total).toFixed(2);
    var allItems = payload.idle || [];
    var limit = qs("idle-limit").value;
    var items = limit === "all" ? allItems : allItems.slice(0, 10);
    setBarHeight("idle-chart", items.length);
    var chart = mount("idle-chart");
    if (!items.length) {
      chart.setOption(emptyOption(), true);
      return;
    }
    var rows = items.slice().reverse();
    chart.setOption({
      tooltip: Object.assign({
        trigger: "axis",
        axisPointer: { type: "shadow" },
        formatter: function (params) {
          var row = rows[params[0].dataIndex];
          return "<strong>" + row.game_name + "</strong><br/>" +
            t("ana.yuan") + ": ¥" + Number(row.net_paid).toFixed(2);
        }
      }, tooltipStyle(tk)),
      grid: { left: 8, right: 36, top: 12, bottom: 28, containLabel: true },
      xAxis: {
        type: "value",
        name: t("ana.yuan"),
        nameLocation: "middle",
        nameGap: 24,
        nameTextStyle: { color: tk.muted },
        axisLabel: { color: tk.muted },
        splitLine: { lineStyle: { color: tk.splitLine, type: "dashed" } }
      },
      yAxis: {
        type: "category",
        data: rows.map(function (r) { return r.game_name; }),
        axisLine: { lineStyle: { color: tk.splitLine } },
        axisLabel: { width: 140, overflow: "truncate", color: tk.text }
      },
      series: [{
        type: "bar",
        barMaxWidth: 22,
        data: rows.map(function (r) { return Number(r.net_paid); }),
        itemStyle: {
          borderRadius: [0, 6, 6, 0],
          color: new echarts.graphic.LinearGradient(0, 0, 1, 0, [
            { offset: 0, color: tk.barIdleStart },
            { offset: 1, color: tk.barIdleEnd }
          ])
        },
        label: {
          show: true,
          position: "right",
          color: tk.text,
          formatter: function (p) { return "¥" + Number(p.value).toFixed(2); }
        }
      }]
    }, true);
  }

  function renderYearly(payload) {
    var tk = themeTokens();
    var chart = mount("yearly-chart");
    var items = payload.items || [];
    if (!items.length) {
      chart.setOption(emptyOption(), true);
    } else {
      chart.setOption({
        tooltip: Object.assign({
          trigger: "axis",
          formatter: function (params) {
            var idx = params[0].dataIndex;
            var item = items[idx];
            var lines = [
              "<strong>" + item.year + "</strong>",
              t("ana.net_paid") + ": ¥" + Number(item.net_paid).toFixed(2),
              t("ana.records_count") + ": " + item.records
            ];
            if (Number(item.refunded) > 0) {
              lines.push(t("ana.refunded") + ": ¥" + Number(item.refunded).toFixed(2));
            }
            return lines.join("<br/>");
          }
        }, tooltipStyle(tk)),
        grid: { left: 8, right: 24, top: 28, bottom: 12, containLabel: true },
        xAxis: {
          type: "category",
          data: items.map(function (i) { return String(i.year); }),
          axisLine: { lineStyle: { color: tk.splitLine } },
          axisLabel: { color: tk.text }
        },
        yAxis: {
          type: "value",
          name: t("ana.yuan"),
          nameTextStyle: { color: tk.muted },
          axisLabel: { color: tk.muted },
          splitLine: { lineStyle: { color: tk.splitLine, type: "dashed" } }
        },
        series: [{
          type: "line",
          smooth: true,
          symbolSize: 8,
          data: items.map(function (i) { return Number(i.net_paid); }),
          lineStyle: { width: 3, color: tk.lineColor },
          itemStyle: { color: tk.lineColor },
          areaStyle: {
            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
              { offset: 0, color: tk.areaTop },
              { offset: 1, color: tk.areaBottom }
            ])
          },
          label: {
            show: true,
            color: tk.text,
            formatter: function (p) { return "¥" + Number(p.value).toFixed(0); }
          }
        }]
      }, true);
    }
    var note = qs("undated-note");
    note.textContent = payload.undated_records
      ? payload.undated_records + " " + t("ana.undated")
      : "";
  }

  function renderZeroCost(payload) {
    var box = qs("zero-cost-list");
    var toggle = qs("zero-cost-toggle");
    box.innerHTML = "";
    var sorted = (payload.zero_cost || []).slice().sort(function (a, b) {
      if (b.play_minutes !== a.play_minutes) {
        return b.play_minutes - a.play_minutes;
      }
      return a.game_name.localeCompare(b.game_name);
    });
    if (!sorted.length) {
      box.textContent = t("ana.no_data");
      toggle.classList.add("d-none");
      return;
    }

    var limit = 15;
    var hasMore = sorted.length > limit;
    toggle.classList.toggle("d-none", !hasMore);
    if (hasMore) {
      toggle.textContent = zeroCostExpanded
        ? t("ana.collapse")
        : t("ana.expand_all", { n: sorted.length });
    }

    var shown = zeroCostExpanded || !hasMore ? sorted : sorted.slice(0, limit);
    var badges = document.createElement("div");
    badges.className = "d-flex flex-wrap gap-2";
    shown.forEach(function (item, index) {
      var chip = document.createElement("span");
      chip.className = "zero-cost-chip";

      var rank = document.createElement("span");
      rank.className = "zero-cost-rank tabular-nums";
      rank.textContent = "#" + (index + 1);

      var name = document.createElement("span");
      name.className = "fw-medium";
      name.textContent = item.game_name;

      var time = document.createElement("span");
      time.className = "text-muted tabular-nums";
      time.textContent = item.play_minutes >= 60
        ? formatHours(item.play_minutes)
        : item.play_minutes + " " + t("ana.minutes");

      chip.appendChild(rank);
      chip.appendChild(name);
      chip.appendChild(time);
      badges.appendChild(chip);
    });
    box.appendChild(badges);
  }

  // 主题或语言变化后重新绘制缓存数据。
  function redrawAll() {
    // 显示设置改变时重新渲染缓存的 API 结果，
    // 无需在浏览器重新计算统计或再次请求。
    if (cache.genres) renderGenres(cache.genres);
    if (cache.costs) {
      renderCost(cache.costs);
      renderIdle(cache.costs);
      renderZeroCost(cache.costs);
    }
    if (cache.yearly) renderYearly(cache.yearly);
  }

  function loadCosts(order) {
    return get("/api/stats/costs?order=" + encodeURIComponent(order)).then(function (payload) {
      cache.costs = payload;
      renderCost(payload);
      renderIdle(payload);
      renderZeroCost(payload);
    });
  }

  function refresh() {
    get("/api/stats/genres").then(function (payload) {
      cache.genres = payload.items || [];
      renderGenres(cache.genres);
    }).catch(function () { mount("genre-chart").setOption(emptyOption(), true); });

    loadCosts(qs("cost-order").value);
    get("/api/stats/yearly").then(function (payload) {
      cache.yearly = payload;
      renderYearly(payload);
    }).catch(function () {
      mount("yearly-chart").setOption(emptyOption(), true);
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    qs("cost-order").addEventListener("change", function () {
      loadCosts(qs("cost-order").value);
    });
    qs("cost-limit").addEventListener("change", function () {
      if (cache.costs) renderCost(cache.costs);
    });
    qs("idle-limit").addEventListener("change", function () {
      if (cache.costs) renderIdle(cache.costs);
    });
    qs("zero-cost-toggle").addEventListener("click", function () {
      zeroCostExpanded = !zeroCostExpanded;
      if (cache.costs) renderZeroCost(cache.costs);
    });
    document.addEventListener("languagechange", refresh);
    document.addEventListener("steam:theme", redrawAll);
    window.addEventListener("resize", function () {
      Object.keys(charts).forEach(function (id) { charts[id].resize(); });
    });
    refresh();
  });
})();

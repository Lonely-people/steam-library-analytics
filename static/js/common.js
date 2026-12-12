// 提供页面共用的请求、提示、图标和确认对话框。
/* Shared UI helpers: inline SVG icons, toast notifications, fetch wrapper,
 * currency formatting and unified Bootstrap confirmation modal. */
(function () {
  "use strict";

  var SVG_NS = "http://www.w3.org/2000/svg";

  // Compact stroke-based SVG paths on a 24x24 grid; "steam" uses fill.
  var ICONS = {
    library: {
      paths: [
        "M4 6a2 2 0 0 1 2-2h3v16H6a2 2 0 0 1-2-2V6z",
        "M9 4h4v16H9z",
        "M13.5 5.2l3.8-1 3.7 13.8-3.8 1z"
      ]
    },
    dashboard: {
      paths: [
        "M4 4h7v7H4z",
        "M13 4h7v4h-7z",
        "M13 10h7v10h-7z",
        "M4 13h7v7H4z"
      ]
    },
    purchases: {
      paths: [
        "M4 5h16v14H4z",
        "M4 10h16",
        "M8 15h3"
      ]
    },
    analytics: {
      paths: [
        "M4 19h16",
        "M7 16v-5",
        "M12 16V7",
        "M17 16v-8"
      ]
    },
    steam: {
      fill: true,
      paths: [
        "M12 2a10 10 0 0 0-9.9 8.6l5.4 2.2a2.9 2.9 0 0 1 1.6-.5l2.4-3.5a3.7 3.7 0 1 1 3.7 3.7h-.1l-3.4 2.5a2.9 2.9 0 0 1-5.8.2l-3.7-1.5A10 10 0 1 0 12 2zm-4.5 14.3l-1.2-.5a2.2 2.2 0 1 0 1.4-3.9l1.2.5a1.5 1.5 0 1 1-1.4 3.9zm7.7-4.5a2.4 2.4 0 1 0 0-4.8 2.4 2.4 0 0 0 0 4.8z"
      ]
    },
    logout: {
      paths: [
        "M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4",
        "M16 17l5-5-5-5",
        "M21 12H9"
      ]
    },
    sun: {
      paths: [
        "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z",
        "M12 2v2",
        "M12 20v2",
        "M4.9 4.9l1.4 1.4",
        "M17.7 17.7l1.4 1.4",
        "M2 12h2",
        "M20 12h2",
        "M4.9 19.1l1.4-1.4",
        "M17.7 6.3l1.4-1.4"
      ]
    },
    moon: {
      paths: ["M20 14.5A8.5 8.5 0 1 1 9.5 4a7 7 0 0 0 10.5 10.5z"]
    },
    globe: {
      paths: [
        "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20z",
        "M2 12h20",
        "M12 2a14 14 0 0 1 0 20",
        "M12 2a14 14 0 0 0 0 20"
      ]
    },
    info: {
      paths: [
        "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20z",
        "M12 16v-4",
        "M12 8h.01"
      ]
    },
    sync: {
      paths: [
        "M21 12a9 9 0 0 1-15.4 6.4L3 16",
        "M3 12A9 9 0 0 1 18.4 5.6L21 8",
        "M3 20v-4h4",
        "M21 4v4h-4"
      ]
    },
    sparkles: {
      paths: [
        "M12 3l1.6 4.4L18 9l-4.4 1.6L12 15l-1.6-4.4L6 9l4.4-1.6L12 3z",
        "M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8L19 15z"
      ]
    },
    trophy: {
      paths: [
        "M8 4h8v5a4 4 0 0 1-8 0V4z",
        "M8 6H5v2a3 3 0 0 0 3 3",
        "M16 6h3v2a3 3 0 0 1-3 3",
        "M12 13v4",
        "M8 21h8"
      ]
    },
    plus: {
      paths: ["M12 5v14", "M5 12h14"]
    },
    edit: {
      paths: [
        "M12 20h9",
        "M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"
      ]
    },
    eye: {
      paths: [
        "M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6z",
        "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z"
      ]
    },
    "eye-off": {
      paths: [
        "M3 3l18 18",
        "M10.6 10.6a2 2 0 0 0 2.8 2.8",
        "M9.4 5.2A10.7 10.7 0 0 1 12 5c6.5 0 10 7 10 7a17 17 0 0 1-3.3 4.3",
        "M6.2 6.2A17 17 0 0 0 2 12s3.5 7 10 7c1.6 0 3-.4 4.2-1"
      ]
    },
    trash: {
      paths: [
        "M3 6h18",
        "M8 6V4h8v2",
        "M19 6l-1 14H6L5 6",
        "M10 11v6",
        "M14 11v6"
      ]
    },
    search: {
      paths: [
        "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14z",
        "M20 20l-3.5-3.5"
      ]
    },
    reset: {
      paths: [
        "M3 12a9 9 0 1 0 3-6.7L3 8",
        "M3 3v5h5"
      ]
    },
    upload: {
      paths: [
        "M12 16V4",
        "M7 9l5-5 5 5",
        "M4 20h16"
      ]
    },
    download: {
      paths: [
        "M12 4v12",
        "M7 11l5 5 5-5",
        "M4 20h16"
      ]
    },
    external: {
      paths: [
        "M14 4h6v6",
        "M10 14L20 4",
        "M20 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1h5"
      ]
    },
    check: {
      paths: [
        "M20 6L9 17l-5-5"
      ]
    },
    warning: {
      paths: [
        "M12 3L2 20h20L12 3z",
        "M12 9v5",
        "M12 17h.01"
      ]
    },
    clock: {
      paths: [
        "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20z",
        "M12 6v6l4 2"
      ]
    },
    wallet: {
      paths: [
        "M3 6h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6z",
        "M16 13h5"
      ]
    },
    gamepad: {
      paths: [
        "M6 11h4",
        "M8 9v4",
        "M15 12h.01",
        "M18 10h.01",
        "M4 9a4 4 0 0 1 4-4h8a4 4 0 0 1 4 4l1 6a3 3 0 0 1-5 2l-2-2h-4l-2 2a3 3 0 0 1-5-2l1-6z"
      ]
    },
    filter: {
      paths: ["M3 5h18l-7 8v5l-4 2v-7L3 5z"]
    },
    "arrow-right": {
      paths: ["M5 12h14", "M13 6l6 6-6 6"]
    },
    "chevron-left": {
      paths: ["M15 18l-6-6 6-6"]
    },
    "chevron-right": {
      paths: ["M9 18l6-6-6-6"]
    },
    "chevrons-left": {
      paths: ["M11 17l-5-5 5-5", "M18 17l-5-5 5-5"]
    },
    "chevrons-right": {
      paths: ["M13 17l5-5-5-5", "M6 17l5-5-5-5"]
    },
    "chevron-down": {
      paths: ["M6 9l6 6 6-6"]
    }
  };

  function createIcon(name, size) {
    var spec = ICONS[name];
    if (!spec) {
      return null;
    }
    var px = size || 16;
    var svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("width", String(px));
    svg.setAttribute("height", String(px));
    svg.setAttribute("aria-hidden", "true");
    if (spec.fill) {
      svg.setAttribute("fill", "currentColor");
    } else {
      svg.setAttribute("fill", "none");
      svg.setAttribute("stroke", "currentColor");
      svg.setAttribute("stroke-width", "1.9");
      svg.setAttribute("stroke-linecap", "round");
      svg.setAttribute("stroke-linejoin", "round");
    }
    spec.paths.forEach(function (d) {
      var path = document.createElementNS(SVG_NS, "path");
      path.setAttribute("d", d);
      svg.appendChild(path);
    });
    return svg;
  }

  function hydrateIcons(root) {
    var scope = root || document;
    scope.querySelectorAll("[data-icon]").forEach(function (slot) {
      var name = slot.getAttribute("data-icon");
      var size = parseInt(slot.getAttribute("data-icon-size") || "15", 10);
      var svg = createIcon(name, size);
      slot.textContent = "";
      if (svg) {
        slot.appendChild(svg);
      }
    });
  }

  function toast(message, isError) {
    var box = document.getElementById("toast-box");
    if (!box) {
      return;
    }
    var el = document.createElement("div");
    el.className = "toast app-toast align-items-center text-white border-0 mb-2 " +
      (isError ? "bg-danger" : "bg-success");
    el.setAttribute("role", "alert");

    var row = document.createElement("div");
    row.className = "d-flex align-items-center";

    var iconWrap = document.createElement("span");
    iconWrap.className = "ms-3 d-inline-flex align-items-center flex-shrink-0";
    var svg = createIcon(isError ? "warning" : "check", 16);
    if (svg) {
      iconWrap.appendChild(svg);
    }

    var body = document.createElement("div");
    body.className = "toast-body";
    body.textContent = message;

    var close = document.createElement("button");
    close.type = "button";
    close.className = "btn-close btn-close-white me-2 m-auto";
    close.setAttribute("data-bs-dismiss", "toast");

    row.appendChild(iconWrap);
    row.appendChild(body);
    row.appendChild(close);
    el.appendChild(row);
    box.appendChild(el);

    var instance = new bootstrap.Toast(el, { delay: 3200 });
    instance.show();
    el.addEventListener("hidden.bs.toast", function () {
      el.remove();
    });
  }

  function request(url, options) {
    return fetch(url, options).then(function (response) {
      // 部分错误没有 JSON 响应体，此时保留 HTTP 状态码。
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

  function money(value) {
    return "¥" + Number(value).toFixed(2);
  }

  function confirmDialog(message, opts) {
    var modalEl = document.getElementById("confirm-modal");
    if (!modalEl || typeof bootstrap === "undefined") {
      return Promise.resolve(window.confirm(message));
    }
    var options = opts || {};
    var titleEl = document.getElementById("confirm-modal-title");
    var bodyEl = document.getElementById("confirm-modal-body");
    var okBtn = document.getElementById("confirm-modal-ok");

    var t = window.i18n ? window.i18n.t : function (k) { return k; };
    titleEl.textContent = options.title || t("confirm.title");
    bodyEl.textContent = message;
    okBtn.textContent = options.confirmText || t("confirm.ok");
    okBtn.className = "btn " + (options.danger === false ? "btn-primary" : "btn-danger");

    return new Promise(function (resolve) {
      // 确认也会关闭模态框，两个事件只能结束一次 Promise。
      var settled = false;
      var modal = bootstrap.Modal.getOrCreateInstance(modalEl);

      function cleanup() {
        okBtn.removeEventListener("click", onConfirm);
        modalEl.removeEventListener("hidden.bs.modal", onHidden);
      }
      function onConfirm() {
        if (settled) return;
        settled = true;
        cleanup();
        modal.hide();
        resolve(true);
      }
      function onHidden() {
        if (settled) return;
        settled = true;
        cleanup();
        resolve(false);
      }

      okBtn.addEventListener("click", onConfirm);
      modalEl.addEventListener("hidden.bs.modal", onHidden);
      modal.show();
    });
  }

  function showPrivacyHelpAlert(box) {
    if (!box) {
      return;
    }
    var t = window.i18n ? window.i18n.t : function (k) { return k; };
    box.className = "alert alert-warning privacy-help-alert fade show mb-3";
    box.setAttribute("role", "alert");
    box.textContent = "";

    var header = document.createElement("div");
    header.className = "d-flex align-items-start gap-2";

    var iconWrap = document.createElement("span");
    iconWrap.className = "ui-icon mt-1 flex-shrink-0";
    var warnSvg = createIcon("warning", 16);
    if (warnSvg) {
      iconWrap.appendChild(warnSvg);
      header.appendChild(iconWrap);
    }

    var title = document.createElement("strong");
    title.className = "flex-grow-1";
    title.setAttribute("data-i18n", "login.error_privacy");
    title.textContent = t("login.error_privacy");
    header.appendChild(title);

    var close = document.createElement("button");
    close.type = "button";
    close.className = "btn-close flex-shrink-0";
    close.setAttribute("aria-label", "Close");
    close.addEventListener("click", function () {
      box.classList.add("d-none");
    });
    header.appendChild(close);
    box.appendChild(header);

    var body = document.createElement("div");
    body.className = "privacy-help-body small mt-2";

    var helpTitle = document.createElement("div");
    helpTitle.className = "fw-semibold mb-1";
    helpTitle.setAttribute("data-i18n", "privacy.help_title");
    helpTitle.textContent = t("privacy.help_title");
    body.appendChild(helpTitle);

    var list = document.createElement("ol");
    list.className = "privacy-help-steps mb-2 ps-3";
    [
      "privacy.step_profile",
      "privacy.step_wait",
      "privacy.step_account",
      "privacy.step_key"
    ].forEach(function (key) {
      var li = document.createElement("li");
      li.setAttribute("data-i18n", key);
      li.textContent = t(key);
      list.appendChild(li);
    });
    body.appendChild(list);

    var actions = document.createElement("div");
    actions.className = "d-flex flex-wrap align-items-center gap-2";

    var link = document.createElement("a");
    link.className = "btn btn-sm btn-outline-warning privacy-settings-link d-inline-flex align-items-center gap-1";
    link.href = "https://steamcommunity.com/my/edit/settings";
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    var extSvg = createIcon("external", 13);
    if (extSvg) {
      link.appendChild(extSvg);
    }
    var linkLabel = document.createElement("span");
    linkLabel.setAttribute("data-i18n", "privacy.open_steam_settings");
    linkLabel.textContent = t("privacy.open_steam_settings");
    link.appendChild(linkLabel);
    actions.appendChild(link);

    var hint = document.createElement("span");
    hint.className = "text-body-secondary";
    hint.setAttribute("data-i18n", "privacy.retry_hint");
    hint.textContent = t("privacy.retry_hint");
    actions.appendChild(hint);

    body.appendChild(actions);
    box.appendChild(body);
    if (window.i18n && typeof window.i18n.apply === "function") {
      window.i18n.apply(box);
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    hydrateIcons(document);
  });

  window.uiCommon = {
    createIcon: createIcon,
    hydrateIcons: hydrateIcons,
    toast: toast,
    request: request,
    money: money,
    confirmDialog: confirmDialog,
    showPrivacyHelpAlert: showPrivacyHelpAlert
  };
})();

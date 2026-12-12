// 在页面绘制前恢复主题，并同步主题切换控件。
/* 主题控制器：首次绘制前应用浅色或深色主题，并保存用户偏好。 */
(function () {
  "use strict";

  var STORAGE_KEY = "steam_library_theme";
  var DEFAULT_THEME = "light";

  function normalize(value) {
    return value === "dark" ? "dark" : "light";
  }

  function getTheme() {
    var saved = null;
    try {
      saved = localStorage.getItem(STORAGE_KEY);
    } catch (e) {
      saved = null;
    }
    return saved === "dark" || saved === "light" ? saved : DEFAULT_THEME;
  }

  function applyThemeAttr(theme) {
    document.documentElement.setAttribute("data-bs-theme", normalize(theme));
  }

  function syncToggle(theme) {
    var btn = document.getElementById("theme-toggle");
    if (!btn) {
      return;
    }
    var isDark = theme === "dark";
    btn.setAttribute("aria-pressed", String(isDark));

    var iconSlot = btn.querySelector("[data-icon]");
    if (iconSlot) {
      iconSlot.setAttribute("data-icon", isDark ? "sun" : "moon");
      if (window.uiCommon && typeof window.uiCommon.hydrateIcons === "function") {
        window.uiCommon.hydrateIcons(btn);
      }
    }

    var label = btn.querySelector("[data-i18n]");
    if (label) {
      var key = isDark ? "theme.to_light" : "theme.to_dark";
      label.setAttribute("data-i18n", key);
      if (window.i18n && typeof window.i18n.t === "function") {
        label.textContent = window.i18n.t(key);
      }
    }
    if (window.i18n && typeof window.i18n.t === "function") {
      btn.setAttribute("title", window.i18n.t("theme.toggle_title"));
    }
  }

  function setTheme(theme) {
    var next = normalize(theme);
    try {
      localStorage.setItem(STORAGE_KEY, next);
    } catch (e) {
      /* 存储不可用时，主题选择仅在当前页面有效。 */
    }
    applyThemeAttr(next);
    syncToggle(next);
    document.dispatchEvent(new CustomEvent("steam:theme", { detail: { theme: next } }));
    return next;
  }

  function toggle() {
    return setTheme(getTheme() === "dark" ? "light" : "dark");
  }

  // 在 <head> 中立即执行，避免页面短暂显示错误主题。
  applyThemeAttr(getTheme());

  document.addEventListener("DOMContentLoaded", function () {
    var current = getTheme();
    syncToggle(current);
    var btn = document.getElementById("theme-toggle");
    if (btn) {
      btn.addEventListener("click", function () {
        toggle();
      });
    }
  });

  document.addEventListener("languagechange", function () {
    syncToggle(getTheme());
  });

  window.theme = {
    getTheme: getTheme,
    setTheme: setTheme,
    toggle: toggle
  };
})();

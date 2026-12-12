// 处理共享导航中的 Steam 登录提示与退出操作。
/* Navbar account behaviour and login notices, shared by every page.
 *
 * The Steam sign-out button and the one-shot login notice both live in
 * base.html, so their handlers must be loaded on every page: signing out
 * works outside the library page, and a login that redirected to
 * /dashboard or /analytics still shows its sync result. */
(function () {
  "use strict";

  function showAlert(box, toneClass, iconName, text) {
    box.className = "alert " + toneClass + " alert-dismissible fade show d-flex align-items-center gap-2";
    box.setAttribute("role", "alert");
    box.textContent = "";
    if (window.uiCommon && typeof window.uiCommon.createIcon === "function") {
      var iconWrap = document.createElement("span");
      iconWrap.className = "ui-icon";
      var svg = window.uiCommon.createIcon(iconName, 16);
      if (svg) {
        iconWrap.appendChild(svg);
        box.appendChild(iconWrap);
      }
    }
    var msg = document.createElement("span");
    msg.className = "flex-grow-1";
    msg.textContent = text;
    var close = document.createElement("button");
    close.type = "button";
    close.className = "btn-close";
    close.setAttribute("data-bs-dismiss", "alert");
    box.appendChild(msg);
    box.appendChild(close);
  }

  function logout() {
    var button = document.getElementById("steam-logout");
    if (button) {
      button.disabled = true;
    }
    fetch("/auth/logout", { method: "POST" })
      .then(function (response) {
        if (!response.ok) {
          throw new Error("HTTP " + response.status);
        }
        window.location.reload();
      })
      .catch(function () {
        if (button) {
          button.disabled = false;
        }
        var box = document.getElementById("login-notice");
        if (box) {
          showAlert(box, "alert-danger", "warning", window.i18n.t("auth.logout_failed"));
        }
      });
  }

  function showLoginNotice() {
    // The login callback stores a one-shot notice on the session; consume
    // it once here so any page reached right after login can display it.
    fetch("/api/auth/me")
      .then(function (response) {
        return response.ok ? response.json() : null;
      })
      .then(function (body) {
        if (!body) {
          return;
        }
        var event = new CustomEvent("steam:auth", {
          detail: {
            authenticated: body.authenticated,
            configured_fallback: Boolean(body.configured_fallback)
          }
        });
        document.dispatchEvent(event);
        var notice = body.notice;
        if (!notice || !notice.key) {
          return;
        }
        var box = document.getElementById("login-notice");
        if (!box) {
          return;
        }
        if (!notice.ok && notice.key === "login.error_privacy" &&
            window.uiCommon && typeof window.uiCommon.showPrivacyHelpAlert === "function") {
          window.uiCommon.showPrivacyHelpAlert(box);
          return;
        }
        var text = notice.ok
          ? window.i18n.t(notice.key, { n: notice.fetched_count || 0 })
          : window.i18n.t(notice.key);
        showAlert(
          box,
          notice.ok ? "alert-success" : "alert-warning",
          notice.ok ? "check" : "warning",
          text
        );
      })
      .catch(function () { /* keep the page usable without the notice */ });
  }

  document.addEventListener("DOMContentLoaded", function () {
    var button = document.getElementById("steam-logout");
    if (button) {
      button.addEventListener("click", logout);
    }
    showLoginNotice();
  });
})();

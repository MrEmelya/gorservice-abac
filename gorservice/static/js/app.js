/* Общие небольшие помощники интерфейса. */
(function () {
  "use strict";

  const escapeMap = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, (char) => escapeMap[char]);
  }

  function formatDate(iso) {
    if (!iso) return "—";
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return "—";
    return new Intl.DateTimeFormat("ru-RU", {
      day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit",
    }).format(date);
  }

  async function api(url, options = {}) {
    const method = options.method || "GET";
    const headers = { Accept: "application/json" };
    const init = { method, headers };
    if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.body);
    }

    let response;
    try {
      response = await fetch(url, init);
    } catch (_error) {
      const networkError = new Error("Нет связи с сервером. Проверьте, что приложение запущено, и повторите действие.");
      networkError.status = 0;
      throw networkError;
    }

    let data = null;
    try {
      data = await response.json();
    } catch (_error) {
      data = null;
    }

    if (!response.ok) {
      if (response.status === 401 && document.body.dataset.page !== "login") {
        window.location.assign("/login");
      }
      const error = new Error((data && data.error) || `Ошибка запроса (код ${response.status}).`);
      error.status = response.status;
      throw error;
    }
    return data || {};
  }

  function showToast(message, type = "success") {
    const root = document.getElementById("toast-root");
    if (!root) return;
    const toast = document.createElement("div");
    toast.className = `toast toast--${type}`;
    toast.setAttribute("role", type === "error" ? "alert" : "status");
    toast.textContent = message;
    root.appendChild(toast);
    const remove = () => toast.remove();
    toast.addEventListener("click", remove);
    window.setTimeout(remove, 4800);
  }

  // Простые модальные окна: показ, закрытие по кнопке и Escape.
  let returnFocus = null;

  function visibleModals() {
    return Array.from(document.querySelectorAll(".modal-overlay")).filter((layer) => !layer.hidden);
  }

  function openModal(id) {
    const layer = document.getElementById(id);
    if (!layer) return;
    if (!visibleModals().length) returnFocus = document.activeElement;
    layer.hidden = false;
    document.body.classList.add("modal-open");
    const modal = layer.querySelector(".modal");
    if (modal) modal.focus({ preventScroll: true });
  }

  function closeModal(id) {
    const layer = id ? document.getElementById(id) : visibleModals().pop();
    if (!layer || layer.hidden) return;
    layer.hidden = true;
    if (!visibleModals().length) {
      document.body.classList.remove("modal-open");
      if (returnFocus && document.contains(returnFocus) && typeof returnFocus.focus === "function") {
        returnFocus.focus({ preventScroll: true });
      }
      returnFocus = null;
    }
  }

  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-close-modal]");
    if (button) {
      event.preventDefault();
      closeModal(button.dataset.closeModal);
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && visibleModals().length) {
      event.preventDefault();
      closeModal();
    }
  });

  function initLogin() {
    const form = document.getElementById("login-form");
    if (!form) return;

    const loginInput = document.getElementById("login-input");
    const passwordInput = document.getElementById("password-input");
    const submitButton = document.getElementById("login-submit");
    const demoButtons = Array.from(document.querySelectorAll("[data-demo-login]"));

    demoButtons.forEach((button) => {
      button.addEventListener("click", () => {
        loginInput.value = button.dataset.demoLogin || "";
        passwordInput.value = "demo1234";
        demoButtons.forEach((item) => { item.disabled = true; });
        submitButton.disabled = true;
        submitButton.textContent = "Входим…";
        form.requestSubmit();
      });
    });

    form.addEventListener("submit", () => {
      submitButton.disabled = true;
      submitButton.textContent = "Входим…";
    });
  }

  window.App = { escapeHtml, formatDate, api, showToast, openModal, closeModal };

  document.addEventListener("DOMContentLoaded", initLogin);
})();

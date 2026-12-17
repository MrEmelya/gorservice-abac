/* Страница заявок: загрузка доступной выборки, простой поиск и смена статуса. */
(function () {
  "use strict";

  if (document.body.dataset.page !== "requests") return;

  const { escapeHtml, formatDate, api, showToast } = window.App;
  const els = {
    body: document.getElementById("requests-body"),
    summary: document.getElementById("request-summary"),
    search: document.getElementById("search-input"),
    status: document.getElementById("status-filter"),
    refresh: document.getElementById("refresh-requests"),
    empty: document.getElementById("requests-empty"),
    emptyTitle: document.getElementById("empty-title"),
    emptyText: document.getElementById("empty-text"),
    reset: document.getElementById("reset-filters"),
    tableWrap: document.querySelector(".table-wrap"),
  };

  const state = {
    items: [],
    statuses: [],
    total: 0,
    query: "",
    statusFilter: "all",
    loading: false,
  };

  const STATUS_TONES = ["new", "work", "done", "ok"];
  const ACTION_TONES = ["primary", "finish", "confirm"];

  function safeTone(value, allowed, fallback) {
    return allowed.includes(value) ? value : fallback;
  }

  function filteredItems() {
    const query = state.query.toLocaleLowerCase("ru");
    return state.items.filter((item) => {
      if (state.statusFilter !== "all" && item.status.code !== state.statusFilter) return false;
      if (!query) return true;
      const haystack = [
        String(item.id), "№" + item.id, item.title, item.address, item.description,
        item.work_type.name, item.department.name, item.district.name, item.status.label,
      ].join(" ").toLocaleLowerCase("ru");
      return haystack.includes(query);
    });
  }

  function actionButtons(item) {
    if (!item.actions.length) return '<span class="read-only">Только просмотр</span>';
    const buttons = item.actions.map((action) => {
      const tone = safeTone(action.tone, ACTION_TONES, "primary");
      return `<button type="button" class="action-btn action-btn--${tone}" data-request-id="${item.id}" data-to-status="${escapeHtml(action.to_status)}">${escapeHtml(action.label)}</button>`;
    });
    return `<div class="request-actions">${buttons.join("")}</div>`;
  }

  function renderStatusOptions() {
    const options = [`<option value="all">Все статусы (${state.total})</option>`];
    state.statuses.forEach((status) => {
      options.push(`<option value="${escapeHtml(status.code)}">${escapeHtml(status.label)} (${status.count})</option>`);
    });
    els.status.innerHTML = options.join("");
    if (!["all", ...state.statuses.map((item) => item.code)].includes(state.statusFilter)) {
      state.statusFilter = "all";
    }
    els.status.value = state.statusFilter;
  }

  function renderList(rows) {
    const html = rows.map((item) => {
      const tone = safeTone(item.status.tone, STATUS_TONES, "new");
      return `
        <tr data-id="${item.id}">
          <td>
            <span class="cell-marker">№ ${item.id} · ${escapeHtml(formatDate(item.created_at))}</span>
            <strong class="cell-title">${escapeHtml(item.title)}</strong>
            <span class="cell-sub">${escapeHtml(item.address)}</span>
            <span class="cell-description" title="${escapeHtml(item.description)}">${escapeHtml(item.description)}</span>
          </td>
          <td>
            <span class="cell-title">${escapeHtml(item.work_type.name)}</span>
            <span class="cell-note">${escapeHtml(item.department.name)}</span>
          </td>
          <td>${escapeHtml(item.district.name)}</td>
          <td><span class="status-badge status--${tone}">${escapeHtml(item.status.label)}</span></td>
          <td class="align-right">${actionButtons(item)}</td>
        </tr>`;
    }).join("");
    els.body.innerHTML = html;
  }

  function applyFilters() {
    const rows = filteredItems();
    const hasFilters = state.query !== "" || state.statusFilter !== "all";
    const noItems = state.items.length === 0;

    if (noItems) {
      els.summary.textContent = "Доступно заявок: 0";
      els.tableWrap.hidden = true;
      els.empty.hidden = false;
      els.emptyTitle.textContent = "Доступных заявок нет";
      els.emptyText.textContent = "Сейчас ни одна заявка не подходит под ваши атрибуты. Если администратор изменит роль, подразделение, район или политики, выборка обновится.";
      els.reset.hidden = !hasFilters;
      return;
    }

    if (rows.length === 0) {
      els.summary.textContent = `Показано: 0 из ${state.total}`;
      els.tableWrap.hidden = true;
      els.empty.hidden = false;
      els.emptyTitle.textContent = "Ничего не найдено";
      els.emptyText.textContent = "Попробуйте изменить поисковый запрос или выбрать другой статус.";
      els.reset.hidden = false;
      return;
    }

    els.empty.hidden = true;
    els.tableWrap.hidden = false;
    renderList(rows);
    els.summary.textContent = hasFilters
      ? `Показано: ${rows.length} из ${state.total}`
      : `Доступно заявок: ${state.total}`;
  }

  function updateUserContext(user) {
    if (!user) return;
    const role = document.getElementById("context-role");
    const department = document.getElementById("context-department");
    const district = document.getElementById("context-district");
    const topbarRole = document.getElementById("topbar-role");
    if (role) role.textContent = user.role.name;
    if (department) department.textContent = user.department ? user.department.name : "не назначено";
    if (district) district.textContent = user.district ? user.district.name : "не назначен";
    if (topbarRole) topbarRole.textContent = user.role.name;
  }

  async function loadRequests({ notify = false, initial = false } = {}) {
    if (state.loading) return;
    state.loading = true;
    els.refresh.disabled = true;
    const originalLabel = els.refresh.textContent;
    if (!initial) els.refresh.textContent = "Обновляем…";

    try {
      const data = await api("/api/requests");
      state.items = data.items;
      state.statuses = data.statuses;
      state.total = data.total;
      updateUserContext(data.user);
      renderStatusOptions();
      applyFilters();
      if (notify) showToast("Список заявок обновлён.", "info");
    } catch (error) {
      if (initial) {
        els.body.innerHTML = `<tr><td colspan="5" class="table-message">Не удалось загрузить заявки: ${escapeHtml(error.message)}</td></tr>`;
        els.summary.textContent = "";
        els.tableWrap.hidden = false;
        els.empty.hidden = true;
      } else {
        showToast(error.message, "error");
      }
    } finally {
      state.loading = false;
      els.refresh.disabled = false;
      els.refresh.textContent = originalLabel;
    }
  }

  async function changeStatus(button, requestId, toStatus) {
    const row = button.closest("tr");
    if (row) row.classList.add("is-updating");
    button.disabled = true;
    button.textContent = "Сохраняем…";
    try {
      const data = await api(`/api/requests/${requestId}/status`, {
        method: "PATCH",
        body: { to_status: toStatus },
      });
      showToast(data.message || "Статус заявки изменён.");
    } catch (error) {
      showToast(error.message, "error");
    }
    await loadRequests();
  }

  els.search.addEventListener("input", () => {
    state.query = els.search.value.trim();
    applyFilters();
  });

  els.status.addEventListener("change", () => {
    state.statusFilter = els.status.value;
    applyFilters();
  });

  els.reset.addEventListener("click", () => {
    state.query = "";
    state.statusFilter = "all";
    els.search.value = "";
    els.status.value = "all";
    applyFilters();
  });

  els.refresh.addEventListener("click", () => loadRequests({ notify: true }));

  els.body.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-request-id]");
    if (!button) return;
    changeStatus(button, Number(button.dataset.requestId), button.dataset.toStatus);
  });

  loadRequests({ initial: true });
})();

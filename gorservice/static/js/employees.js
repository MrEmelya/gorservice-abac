/* Страница сотрудников: список и изменение атрибутов через простую форму. */
(function () {
  "use strict";

  if (document.body.dataset.page !== "employees") return;

  const { escapeHtml, api, showToast, openModal, closeModal } = window.App;
  const els = {
    body: document.getElementById("employees-body"),
    count: document.getElementById("employees-count"),
    error: document.getElementById("employees-error"),
    errorText: document.getElementById("employees-error-text"),
    retry: document.getElementById("employees-retry"),
    form: document.getElementById("employee-form"),
    name: document.getElementById("employee-name"),
    login: document.getElementById("employee-login"),
    role: document.getElementById("employee-role"),
    department: document.getElementById("employee-department"),
    district: document.getElementById("employee-district"),
    save: document.getElementById("employee-save"),
  };

  const state = { users: [], roles: [], departments: [], districts: [], currentUserId: null };
  let editing = null;

  function initials(name) {
    return String(name || "").trim().split(/\s+/).slice(0, 2).map((part) => part[0].toUpperCase()).join("") || "?";
  }

  function emptyCell() {
    return '<span class="cell-empty">Не назначено</span>';
  }

  function renderRows() {
    els.count.textContent = `Всего сотрудников: ${state.users.length}`;
    els.body.innerHTML = state.users.map((user) => {
      const roleClass = ["admin", "head", "executor", "inspector"].includes(user.role.code)
        ? ` role-badge--${user.role.code}`
        : "";
      const current = user.id === state.currentUserId ? '<span class="current-mark">это вы</span>' : "";
      const department = user.department ? escapeHtml(user.department.name) : emptyCell();
      const district = user.district ? escapeHtml(user.district.name) : emptyCell();
      return `
        <tr data-user-id="${user.id}">
          <td>
            <div class="person-cell">
              <span class="avatar" aria-hidden="true">${escapeHtml(initials(user.full_name))}</span>
              <div>
                <strong class="cell-title">${escapeHtml(user.full_name)}${current}</strong>
                <span class="cell-sub">${escapeHtml(user.position)} · <code>${escapeHtml(user.login)}</code></span>
              </div>
            </div>
          </td>
          <td><span class="role-badge${roleClass}">${escapeHtml(user.role.name)}</span></td>
          <td>${department}</td>
          <td>${district}</td>
          <td class="align-right"><button type="button" class="btn btn--secondary btn--small" data-edit-user="${user.id}">Изменить</button></td>
        </tr>`;
    }).join("");
  }

  async function loadUsers() {
    els.retry.disabled = true;
    try {
      const data = await api("/api/admin/users");
      state.users = data.users;
      state.roles = data.roles;
      state.departments = data.departments;
      state.districts = data.districts;
      state.currentUserId = data.current_user_id;
      els.error.hidden = true;
      renderRows();
    } catch (error) {
      els.error.hidden = false;
      els.errorText.textContent = error.message;
      els.body.innerHTML = '<tr><td colspan="5" class="table-message">Список сотрудников недоступен.</td></tr>';
      els.count.textContent = "";
    } finally {
      els.retry.disabled = false;
    }
  }

  function fillSelect(select, options, selectedValue, emptyLabel = null) {
    const items = emptyLabel !== null ? [`<option value="">${escapeHtml(emptyLabel)}</option>`] : [];
    options.forEach((option) => {
      items.push(`<option value="${option.id}">${escapeHtml(option.name)}</option>`);
    });
    select.innerHTML = items.join("");
    select.value = selectedValue === null || selectedValue === undefined ? "" : String(selectedValue);
  }

  function openEdit(userId) {
    const user = state.users.find((item) => item.id === userId);
    if (!user) return;
    editing = user;
    els.name.textContent = user.full_name;
    els.login.textContent = `@${user.login}`;
    fillSelect(els.role, state.roles, user.role.id);
    fillSelect(els.department, state.departments, user.department ? user.department.id : null, "Не назначено");
    fillSelect(els.district, state.districts, user.district ? user.district.id : null, "Не назначено");
    openModal("employee-modal");
  }

  els.body.addEventListener("click", (event) => {
    const button = event.target.closest("[data-edit-user]");
    if (button) openEdit(Number(button.dataset.editUser));
  });

  els.retry.addEventListener("click", loadUsers);

  els.form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!editing || els.save.disabled) return;
    const saveLabel = els.save.textContent;
    els.save.disabled = true;
    els.save.textContent = "Сохраняем…";
    try {
      const data = await api(`/api/admin/users/${editing.id}`, {
        method: "PATCH",
        body: {
          role_id: Number(els.role.value),
          department_id: els.department.value ? Number(els.department.value) : null,
          district_id: els.district.value ? Number(els.district.value) : null,
        },
      });
      showToast(data.message || "Атрибуты сотрудника сохранены.");
      closeModal("employee-modal");
      if (editing.id === state.currentUserId) {
        window.location.assign("/");
        return;
      }
      editing = null;
      await loadUsers();
    } catch (error) {
      showToast(error.message, "error");
    } finally {
      els.save.disabled = false;
      els.save.textContent = saveLabel;
    }
  });

  loadUsers();
})();

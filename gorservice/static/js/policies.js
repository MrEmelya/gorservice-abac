/* Страница политик: список правил из БД, включение и простая форма редактирования. */
(function () {
  "use strict";

  if (document.body.dataset.page !== "policies") return;

  const { escapeHtml, api, showToast, openModal, closeModal } = window.App;

  const els = {
    list: document.getElementById("policies-list"),
    summary: document.getElementById("policy-summary"),
    empty: document.getElementById("policies-empty"),
    error: document.getElementById("policies-error"),
    errorText: document.getElementById("policies-error-text"),
    retry: document.getElementById("policies-retry"),
    add: document.getElementById("add-policy"),
    emptyAdd: document.getElementById("empty-add-policy"),
    modalTitle: document.getElementById("policy-modal-title"),
    form: document.getElementById("policy-form"),
    formError: document.getElementById("policy-form-error"),
    id: document.getElementById("policy-id"),
    title: document.getElementById("policy-title"),
    description: document.getElementById("policy-description"),
    action: document.getElementById("policy-action"),
    effect: document.getElementById("policy-effect"),
    enabled: document.getElementById("policy-enabled"),
    subjectRole: document.getElementById("policy-subject-role"),
    deptMode: document.getElementById("policy-resource-department-mode"),
    deptFixedWrap: document.getElementById("policy-resource-department-fixed-wrap"),
    deptFixed: document.getElementById("policy-resource-department-fixed"),
    districtMode: document.getElementById("policy-resource-district-mode"),
    districtFixedWrap: document.getElementById("policy-resource-district-fixed-wrap"),
    districtFixed: document.getElementById("policy-resource-district-fixed"),
    statusMode: document.getElementById("policy-status-mode"),
    statusesWrap: document.getElementById("policy-statuses-wrap"),
    statuses: document.getElementById("policy-statuses"),
    save: document.getElementById("policy-save"),
  };

  const state = { policies: [], actions: [], roles: [], departments: [], districts: [], statuses: [] };

  const SUBJECT_LABELS = {
    role_code: "роль",
    department_id: "подразделение сотрудника",
    district_id: "район сотрудника",
    user_id: "id сотрудника",
  };
  const RESOURCE_LABELS = {
    department_id: "подразделение заявки",
    district_id: "район заявки",
    status: "статус заявки",
    work_type_id: "вид работ",
    priority: "приоритет",
  };

  function attributeLabel(scope, attribute) {
    if (scope === "subject") return SUBJECT_LABELS[attribute] || `subject.${attribute}`;
    if (scope === "resource") return RESOURCE_LABELS[attribute] || `resource.${attribute}`;
    return `${scope}.${attribute}`;
  }

  function displayValue(scope, attribute, value) {
    if (attribute === "role_code") {
      const role = state.roles.find((item) => item.code === value);
      if (role) return role.name;
    }
    if (attribute === "department_id") {
      const department = state.departments.find((item) => item.id === value);
      if (department) return department.name;
    }
    if (attribute === "district_id") {
      const district = state.districts.find((item) => item.id === value);
      if (district) return district.name;
    }
    if (attribute === "status") {
      const status = state.statuses.find((item) => item.code === value);
      if (status) return status.label;
    }
    return String(value);
  }

  function describeOperator(scope, attribute, operator, value) {
    const label = attributeLabel(scope, attribute);
    if (operator === "eq") return `${label} = «${displayValue(scope, attribute, value)}»`;
    if (operator === "ne") return `${label} не равно «${displayValue(scope, attribute, value)}»`;
    if (operator === "in") {
      return `${label} — один из: ${value.map((item) => `«${displayValue(scope, attribute, item)}»`).join(", ")}`;
    }
    if (operator === "not_in") {
      return `${label} не входит в: ${value.map((item) => `«${displayValue(scope, attribute, item)}»`).join(", ")}`;
    }
    if (operator === "eq_subject") return `${label} = ${attributeLabel("subject", value)}`;
    return `${scope}.${attribute} ${operator} ${JSON.stringify(value)}`;
  }

  function describeConditions(policy) {
    const lines = [];
    const conditions = policy.conditions || {};
    const scopeOrder = ["subject", "resource", "environment"];
    scopeOrder.filter((scope) => conditions[scope]).forEach((scope) => {
      const section = conditions[scope] || {};
      Object.keys(section).forEach((attribute) => {
        const operators = section[attribute] || {};
        Object.keys(operators).forEach((operator) => {
          lines.push(describeOperator(scope, attribute, operator, operators[operator]));
        });
      });
    });
    return lines;
  }

  function renderList() {
    const enabledCount = state.policies.filter((policy) => policy.enabled).length;
    const denyCount = state.policies.filter((policy) => policy.effect === "deny").length;
    els.summary.textContent = `Правил: ${state.policies.length} · включено: ${enabledCount} · запретов: ${denyCount}`;

    if (!state.policies.length) {
      els.list.innerHTML = "";
      els.empty.hidden = false;
      return;
    }
    els.empty.hidden = true;

    els.list.innerHTML = state.policies.map((policy) => {
      const allow = policy.effect === "allow";
      const description = policy.description
        ? `<p class="policy-item__desc">${escapeHtml(policy.description)}</p>` : "";
      const lines = describeConditions(policy);
      const conditionText = lines.length
        ? lines.map((line) => escapeHtml(line)).join("; ")
        : "не заданы — правило действует для любого субъекта и любой заявки";
      return `
        <article class="policy-item${policy.enabled ? "" : " is-disabled"}" data-policy-id="${policy.id}">
          <div class="policy-item__main">
            <div class="policy-item__title-row">
              <h3>${escapeHtml(policy.title)}</h3>
              <span class="badge badge--${allow ? "allow" : "deny"}">${allow ? "Разрешает" : "Запрещает"}</span>
              <span class="badge ${policy.enabled ? "badge--on" : "badge--off"}">${policy.enabled ? "Включена" : "Отключена"}</span>
            </div>
            ${description}
            <div class="policy-item__meta">
              <div><strong>Действие:</strong> ${escapeHtml(policy.action_label)} <code>${escapeHtml(policy.action)}</code></div>
              <div><strong>Условия:</strong> ${conditionText}</div>
            </div>
          </div>
          <div class="policy-item__controls">
            <label class="toggle" title="Включить или отключить правило">
              <input type="checkbox" data-toggle-policy="${policy.id}"${policy.enabled ? " checked" : ""}>
              <span>Включена</span>
            </label>
            <button type="button" class="btn btn--secondary" data-edit-policy="${policy.id}">Изменить</button>
            <button type="button" class="btn btn--danger" data-delete-policy="${policy.id}">Удалить</button>
          </div>
        </article>`;
    }).join("");
  }

  function populateStaticOptions() {
    const actionOptions = state.actions.map((action) =>
      `<option value="${escapeHtml(action.code)}">${escapeHtml(action.label)} (${escapeHtml(action.code)})</option>`);
    actionOptions.push('<option value="*">Любое действие (*)</option>');
    els.action.innerHTML = actionOptions.join("");

    els.subjectRole.innerHTML = ['<option value="">Любая роль</option>']
      .concat(state.roles.map((role) => `<option value="${escapeHtml(role.code)}">${escapeHtml(role.name)} (${escapeHtml(role.code)})</option>`))
      .join("");

    els.deptFixed.innerHTML = state.departments.map((item) =>
      `<option value="${item.id}">${escapeHtml(item.name)}</option>`).join("");
    els.districtFixed.innerHTML = state.districts.map((item) =>
      `<option value="${item.id}">${escapeHtml(item.name)}</option>`).join("");
    els.statuses.innerHTML = state.statuses.map((status) =>
      `<label class="check-option"><input type="checkbox" value="${escapeHtml(status.code)}"><span>${escapeHtml(status.label)}</span></label>`).join("");
  }

  async function loadPolicies({ notify = false } = {}) {
    els.retry.disabled = true;
    try {
      const data = await api("/api/admin/policies");
      state.policies = data.policies;
      state.actions = data.actions;
      state.roles = data.roles;
      state.departments = data.departments;
      state.districts = data.districts;
      state.statuses = data.statuses;
      els.error.hidden = true;
      populateStaticOptions();
      renderList();
      if (notify) showToast("Список политик обновлён.", "info");
    } catch (error) {
      if (error.status === 403) {
        window.location.assign("/");
        return;
      }
      els.error.hidden = false;
      els.errorText.textContent = error.message;
    } finally {
      els.retry.disabled = false;
    }
  }

  function syncVisibility() {
    els.deptFixedWrap.hidden = els.deptMode.value !== "fixed";
    els.districtFixedWrap.hidden = els.districtMode.value !== "fixed";
    els.statusesWrap.hidden = els.statusMode.value !== "selected";
  }

  function hideFormError() {
    els.formError.hidden = true;
    els.formError.textContent = "";
  }

  function showFormError(message) {
    els.formError.textContent = message;
    els.formError.hidden = false;
  }

  function openForm(policy = null) {
    hideFormError();
    els.form.reset();
    els.id.value = policy ? String(policy.id) : "";
    els.modalTitle.textContent = policy ? "Изменить политику" : "Новая политика";
    els.title.value = policy ? policy.title : "";
    els.description.value = policy ? policy.description : "";
    els.action.value = policy ? policy.action : "request.view";
    els.effect.value = policy ? policy.effect : "allow";
    els.enabled.checked = policy ? policy.enabled : true;

    const conditions = policy ? policy.conditions || {} : {};
    const subject = conditions.subject || {};
    const resource = conditions.resource || {};

    els.subjectRole.value = subject.role_code && typeof subject.role_code.eq === "string"
      ? subject.role_code.eq : "";

    const department = resource.department_id || {};
    if (department.eq_subject === "department_id") {
      els.deptMode.value = "own";
    } else if (Object.prototype.hasOwnProperty.call(department, "eq")) {
      els.deptMode.value = "fixed";
      els.deptFixed.value = String(department.eq);
    } else {
      els.deptMode.value = "any";
    }

    const district = resource.district_id || {};
    if (district.eq_subject === "district_id") {
      els.districtMode.value = "own";
    } else if (Object.prototype.hasOwnProperty.call(district, "eq")) {
      els.districtMode.value = "fixed";
      els.districtFixed.value = String(district.eq);
    } else {
      els.districtMode.value = "any";
    }

    const status = resource.status || {};
    let selectedStatuses = [];
    if (Array.isArray(status.in)) {
      selectedStatuses = status.in;
      els.statusMode.value = "selected";
    } else if (typeof status.eq === "string") {
      selectedStatuses = [status.eq];
      els.statusMode.value = "selected";
    } else {
      els.statusMode.value = "any";
    }
    Array.from(els.statuses.querySelectorAll('input[type="checkbox"]')).forEach((checkbox) => {
      checkbox.checked = selectedStatuses.includes(checkbox.value);
    });

    syncVisibility();
    openModal("policy-modal");
    els.title.focus({ preventScroll: true });
  }

  function collectConditions() {
    const conditions = {};
    if (els.subjectRole.value) {
      conditions.subject = { role_code: { eq: els.subjectRole.value } };
    }

    const resource = {};
    if (els.deptMode.value === "own") {
      resource.department_id = { eq_subject: "department_id" };
    } else if (els.deptMode.value === "fixed") {
      resource.department_id = { eq: Number(els.deptFixed.value) };
    }
    if (els.districtMode.value === "own") {
      resource.district_id = { eq_subject: "district_id" };
    } else if (els.districtMode.value === "fixed") {
      resource.district_id = { eq: Number(els.districtFixed.value) };
    }
    if (els.statusMode.value === "selected") {
      const selected = Array.from(els.statuses.querySelectorAll('input[type="checkbox"]:checked')).map((item) => item.value);
      if (!selected.length) {
        throw new Error("Отметьте хотя бы один статус или выберите «Любой статус».");
      }
      resource.status = { in: selected };
    }
    if (Object.keys(resource).length) conditions.resource = resource;
    return conditions;
  }

  async function savePolicy(event) {
    event.preventDefault();
    if (els.save.disabled) return;
    hideFormError();

    const title = els.title.value.trim();
    if (!title) {
      showFormError("Введите название правила.");
      els.title.focus();
      return;
    }

    let conditions;
    try {
      conditions = collectConditions();
    } catch (error) {
      showFormError(error.message);
      return;
    }

    const policyId = els.id.value;
    const payload = {
      title,
      description: els.description.value.trim(),
      effect: els.effect.value,
      action: els.action.value,
      enabled: els.enabled.checked,
      conditions,
    };

    const originalLabel = els.save.textContent;
    els.save.disabled = true;
    els.save.textContent = "Сохраняем…";
    try {
      const data = await api(policyId ? `/api/admin/policies/${policyId}` : "/api/admin/policies", {
        method: policyId ? "PATCH" : "POST",
        body: payload,
      });
      showToast(data.message || "Политика сохранена.");
      closeModal("policy-modal");
      await loadPolicies();
    } catch (error) {
      showFormError(error.message);
    } finally {
      els.save.disabled = false;
      els.save.textContent = originalLabel;
    }
  }

  els.form.addEventListener("submit", savePolicy);
  els.deptMode.addEventListener("change", syncVisibility);
  els.districtMode.addEventListener("change", syncVisibility);
  els.statusMode.addEventListener("change", syncVisibility);
  els.retry.addEventListener("click", () => loadPolicies({ notify: true }));

  function openNew() {
    openForm(null);
  }
  els.add.addEventListener("click", openNew);
  els.emptyAdd.addEventListener("click", openNew);

  els.list.addEventListener("change", async (event) => {
    const checkbox = event.target.closest("[data-toggle-policy]");
    if (!checkbox) return;
    const id = Number(checkbox.dataset.togglePolicy);
    const enabled = checkbox.checked;
    checkbox.disabled = true;
    try {
      const data = await api(`/api/admin/policies/${id}`, { method: "PATCH", body: { enabled } });
      showToast(data.message || "Политика обновлена.");
      await loadPolicies();
    } catch (error) {
      checkbox.checked = !enabled;
      checkbox.disabled = false;
      showToast(error.message, "error");
      if (error.status === 403) window.location.assign("/");
    }
  });

  els.list.addEventListener("click", async (event) => {
    const editButton = event.target.closest("[data-edit-policy]");
    if (editButton) {
      const policy = state.policies.find((item) => item.id === Number(editButton.dataset.editPolicy));
      if (policy) openForm(policy);
      return;
    }

    const deleteButton = event.target.closest("[data-delete-policy]");
    if (!deleteButton) return;
    const id = Number(deleteButton.dataset.deletePolicy);
    const policy = state.policies.find((item) => item.id === id);
    if (!policy || !window.confirm(`Удалить политику «${policy.title}»? Это действие нельзя отменить.`)) return;
    deleteButton.disabled = true;
    try {
      const data = await api(`/api/admin/policies/${id}`, { method: "DELETE" });
      showToast(data.message || "Политика удалена.");
      await loadPolicies();
    } catch (error) {
      deleteButton.disabled = false;
      showToast(error.message, "error");
      if (error.status === 403) window.location.assign("/");
    }
  });

  loadPolicies();
})();

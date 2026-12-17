"""HTTP-интерфейс приложения: страницы и JSON API."""

from __future__ import annotations

from collections import Counter
from functools import wraps
from typing import Any

from flask import (
    Blueprint,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash

from . import access, repository
from .abac import EFFECTS, PolicyValidationError, normalize_conditions
from .db import get_db

bp = Blueprint("web", __name__)

PRIORITY_LABELS = {
    "high": "Высокий приоритет",
    "normal": "Обычный приоритет",
    "low": "Низкий приоритет",
}


# ---------------------------------------------------------------------------
# Сессия и общие помощники
# ---------------------------------------------------------------------------


@bp.before_app_request
def load_logged_in_user() -> None:
    if request.endpoint == "static":
        return
    g.user = None
    user_id = session.get("user_id")
    if user_id is None:
        return
    user = repository.get_user_by_id(get_db(), user_id)
    if user is None or not user["is_active"]:
        session.clear()
        return
    g.user = user


@bp.app_context_processor
def inject_permissions() -> dict:
    def can_access(action: str) -> bool:
        return bool(g.get("user")) and access.allowed(action)

    user = g.get("user")
    has_visible_requests = False
    if user is not None:
        has_visible_requests = bool(access.visible_requests(repository.list_requests(get_db()), user=user))

    return {
        "can_access": can_access,
        "current_user": user,
        "has_visible_requests": has_visible_requests,
    }


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is None:
            return redirect(url_for("web.login"))
        return view(*args, **kwargs)

    return wrapped


def _api_error(message: str, status: int, **extra):
    return jsonify(error=message, **extra), status


def _json_payload() -> dict | None:
    payload = request.get_json(silent=True)
    return payload if isinstance(payload, dict) else None


def _landing_url() -> str:
    return url_for(f"web.{access.start_page(g.user)}")


# ---------------------------------------------------------------------------
# Представление данных
# ---------------------------------------------------------------------------


def serialize_user(user) -> dict[str, Any]:
    return {
        "id": user["id"],
        "login": user["login"],
        "full_name": user["full_name"],
        "position": user["position"],
        "role": {
            "id": user["role_id"],
            "code": user["role_code"],
            "name": user["role_name"],
            "description": user["role_description"],
        },
        "department": (
            {"id": user["department_id"], "name": user["department_name"]}
            if user["department_id"] is not None
            else None
        ),
        "district": (
            {"id": user["district_id"], "name": user["district_name"]}
            if user["district_id"] is not None
            else None
        ),
    }


def _status_labels() -> dict[str, str]:
    if "_status_labels" not in g:
        g._status_labels = {row["code"]: row["label"] for row in repository.list_statuses(get_db())}
    return g._status_labels


def serialize_request(row, include_history: bool = True) -> dict[str, Any]:
    db = get_db()
    resource = repository.request_attributes(row)
    labels = _status_labels()
    actions = []
    for transition in repository.list_transitions(db, row["status"]):
        decision = access.decide(transition["permission_action"], resource)
        if decision.allowed:
            actions.append(
                {
                    "to_status": transition["to_status"],
                    "to_label": labels.get(transition["to_status"], transition["to_status"]),
                    "label": transition["label"],
                    "tone": transition["button_tone"],
                }
            )
    history = []
    if include_history:
        for event in repository.get_request_history(db, row["id"]):
            history.append(
                {
                    "id": event["id"],
                    "from_status": event["from_status"],
                    "from_label": event["from_label"],
                    "to_status": event["to_status"],
                    "to_label": event["to_label"],
                    "actor_name": event["actor_name"] or "Система",
                    "created_at": event["created_at"],
                }
            )
    return {
        "id": row["id"],
        "title": row["title"],
        "description": row["description"],
        "address": row["address"],
        "priority": row["priority"],
        "priority_label": PRIORITY_LABELS.get(row["priority"], row["priority"]),
        "work_type": {"id": row["work_type_id"], "code": row["work_type_code"], "name": row["work_type_name"]},
        "department": {"id": row["department_id"], "name": row["department_name"]},
        "district": {"id": row["district_id"], "name": row["district_name"]},
        "status": {"code": row["status"], "label": row["status_label"], "tone": row["status_tone"]},
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "actions": actions,
        "history": history,
    }


def serialize_policy(row, action_labels: dict[str, str] | None = None) -> dict[str, Any]:
    if action_labels is None:
        action_labels = {a["code"]: a["label"] for a in repository.list_actions(get_db())}
    return {
        "id": row["id"],
        "title": row["title"],
        "description": row["description"],
        "effect": row["effect"],
        "action": row["action"],
        "action_label": "Любое действие" if row["action"] == "*" else action_labels.get(row["action"], row["action"]),
        "conditions": normalize_conditions(row["conditions"]),
        "enabled": bool(row["enabled"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


# ---------------------------------------------------------------------------
# Страницы
# ---------------------------------------------------------------------------


@bp.get("/")
def index():
    if g.get("user") is None:
        return redirect(url_for("web.login"))
    return redirect(_landing_url())


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.get("user") is not None:
        return redirect(_landing_url())
    error = None
    login_value = ""
    if request.method == "POST":
        login_value = request.form.get("login", "").strip()
        password = request.form.get("password", "")
        record = repository.get_login_record(get_db(), login_value)
        if record is not None and record["is_active"] and check_password_hash(record["password_hash"], password):
            session.clear()
            session.permanent = True
            session["user_id"] = record["id"]
            # В этом же запросе g.user ещё не был загружен: подставляем пользователя,
            # чтобы сразу выбрать стартовую страницу по его правам.
            g.user = repository.get_user_by_id(get_db(), record["id"])
            return redirect(_landing_url())
        error = "Неверный логин или пароль. Проверьте раскладку клавиатуры."
    return render_template("login.html", error=error, login_value=login_value)


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("web.login"))


@bp.get("/requests")
@login_required
def requests_page():
    return render_template("requests.html")


@bp.get("/admin/employees")
@login_required
def employees_page():
    if not access.allowed("admin.users.manage"):
        return render_template("denied.html", action="admin.users.manage"), 403
    return render_template("employees.html")


@bp.get("/admin/policies")
@login_required
def policies_page():
    if not access.allowed("admin.policies.manage"):
        return render_template("denied.html", action="admin.policies.manage"), 403
    return render_template("policies.html")


# ---------------------------------------------------------------------------
# API заявок
# ---------------------------------------------------------------------------


@bp.get("/api/requests")
def api_requests():
    if g.get("user") is None:
        return _api_error("Требуется вход в систему.", 401)
    db = get_db()
    all_requests = repository.list_requests(db)
    visible = access.visible_requests(all_requests, user=g.user)
    items = [serialize_request(row) for row in visible]
    counts = Counter(row["status"] for row in visible)
    statuses = [
        {
            "code": row["code"],
            "label": row["label"],
            "tone": row["tone"],
            "count": counts.get(row["code"], 0),
        }
        for row in repository.list_statuses(db)
    ]
    # user нужен интерфейсу, чтобы после нажатия «Обновить» подпись с текущими
    # атрибутами не отставала от новых прав (если администратор их только что изменил).
    return jsonify(items=items, statuses=statuses, total=len(items), user=serialize_user(g.user))


@bp.patch("/api/requests/<int:request_id>/status")
def api_change_request_status(request_id: int):
    if g.get("user") is None:
        return _api_error("Требуется вход в систему.", 401)
    payload = _json_payload()
    if payload is None or not isinstance(payload.get("to_status"), str) or not payload["to_status"].strip():
        return _api_error("Укажите целевой статус в поле to_status.", 400)
    to_status = payload["to_status"].strip()
    db = get_db()

    conn_transaction = False
    try:
        db.execute("BEGIN IMMEDIATE")
        conn_transaction = True
        current = repository.get_request(db, request_id)
        if current is None:
            db.execute("ROLLBACK")
            conn_transaction = False
            return _api_error("Заявка не найдена.", 404)

        transition = next(
            (t for t in repository.list_transitions(db, current["status"]) if t["to_status"] == to_status),
            None,
        )
        if transition is None:
            db.execute("ROLLBACK")
            conn_transaction = False
            return _api_error("Такой переход статуса не предусмотрен маршрутом.", 409)

        decision = access.decide(transition["permission_action"], repository.request_attributes(current))
        if not decision.allowed:
            db.execute("ROLLBACK")
            conn_transaction = False
            return _api_error(
                "Действие недоступно: политики доступа не разрешают его для ваших атрибутов.",
                403,
                reason=decision.reason,
                action=transition["permission_action"],
            )

        now = repository.utc_now_iso()
        cursor = db.execute(
            "UPDATE requests SET status = ?, updated_at = ? WHERE id = ? AND status = ?",
            (to_status, now, request_id, current["status"]),
        )
        if cursor.rowcount != 1:
            db.execute("ROLLBACK")
            conn_transaction = False
            return _api_error("Статус заявки уже изменился. Обновите список и повторите действие.", 409)

        db.execute(
            """INSERT INTO request_events (request_id, from_status, to_status, actor_id, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (request_id, current["status"], to_status, g.user["id"], now),
        )
        db.execute("COMMIT")
        conn_transaction = False
    except Exception:
        if conn_transaction:
            db.execute("ROLLBACK")
        raise

    updated = repository.get_request(db, request_id)
    labels = _status_labels()
    message = f"Заявка №{request_id}: статус изменён на «{labels.get(to_status, to_status)}»."
    response_request = None
    if access.allowed("request.view", repository.request_attributes(updated)):
        response_request = serialize_request(updated)
    return jsonify(ok=True, message=message, request=response_request)


# ---------------------------------------------------------------------------
# API сотрудников
# ---------------------------------------------------------------------------


@bp.get("/api/admin/users")
def api_admin_users():
    if g.get("user") is None:
        return _api_error("Требуется вход в систему.", 401)
    if not access.allowed("admin.users.manage"):
        return _api_error("Недостаточно прав для управления сотрудниками.", 403)
    db = get_db()
    return jsonify(
        users=[serialize_user(row) for row in repository.list_users(db)],
        roles=[dict(row) for row in repository.list_roles(db)],
        departments=[dict(row) for row in repository.list_departments(db)],
        districts=[dict(row) for row in repository.list_districts(db)],
        current_user_id=g.user["id"],
    )


def _coerce_optional_id(value: Any) -> tuple[int | None, str | None]:
    if value is None or value == "":
        return None, None
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        return None, "ожидается целое число или пустое значение"
    try:
        return int(value), None
    except (TypeError, ValueError):
        return None, "ожидается целое число или пустое значение"


@bp.patch("/api/admin/users/<int:user_id>")
def api_admin_update_user(user_id: int):
    if g.get("user") is None:
        return _api_error("Требуется вход в систему.", 401)
    if not access.allowed("admin.users.manage"):
        return _api_error("Недостаточно прав для изменения сотрудников.", 403)
    payload = _json_payload()
    if payload is None:
        return _api_error("Ожидается JSON-объект с атрибутами сотрудника.", 400)
    db = get_db()
    target = repository.get_user_by_id(db, user_id)
    if target is None:
        return _api_error("Сотрудник не найден.", 404)

    role_ids = {row["id"] for row in repository.list_roles(db)}
    department_ids = {row["id"] for row in repository.list_departments(db)}
    district_ids = {row["id"] for row in repository.list_districts(db)}
    known_keys = {"role_id", "department_id", "district_id"}
    if not any(key in payload for key in known_keys):
        return _api_error("Не переданы изменяемые атрибуты сотрудника.", 400)

    new_role = target["role_id"]
    new_department = target["department_id"]
    new_district = target["district_id"]

    if "role_id" in payload:
        value, error = _coerce_optional_id(payload["role_id"])
        if error or value is None:
            return _api_error("Некорректная роль: ожидается идентификатор роли.", 400)
        if value not in role_ids:
            return _api_error("Роль не найдена.", 400)
        new_role = value

    for key, valid_ids, current_value, label in (
        ("department_id", department_ids, target["department_id"], "Подразделение"),
        ("district_id", district_ids, target["district_id"], "Район"),
    ):
        if key not in payload:
            continue
        value, error = _coerce_optional_id(payload[key])
        if error:
            return _api_error(f"{label}: {error}.", 400)
        if value is not None and value not in valid_ids:
            return _api_error(f"{label} не найдено.", 400)
        if key == "department_id":
            new_department = value
        else:
            new_district = value

    repository.update_user_attributes(db, user_id, new_role, new_department, new_district)
    updated = repository.get_user_by_id(db, user_id)
    return jsonify(
        ok=True,
        user=serialize_user(updated),
        message=f"Атрибуты сотрудника «{updated['full_name']}» обновлены. Права уже пересчитаны.",
    )


# ---------------------------------------------------------------------------
# API политик
# ---------------------------------------------------------------------------


@bp.get("/api/admin/policies")
def api_admin_policies():
    if g.get("user") is None:
        return _api_error("Требуется вход в систему.", 401)
    if not access.allowed("admin.policies.manage"):
        return _api_error("Недостаточно прав для управления политиками.", 403)
    db = get_db()
    actions = [dict(row) for row in repository.list_actions(db)]
    action_labels = {row["code"]: row["label"] for row in actions}
    rows = db.execute("SELECT * FROM policies ORDER BY id").fetchall()
    return jsonify(
        policies=[serialize_policy(row, action_labels) for row in rows],
        actions=actions,
        roles=[dict(row) for row in repository.list_roles(db)],
        departments=[dict(row) for row in repository.list_departments(db)],
        districts=[dict(row) for row in repository.list_districts(db)],
        statuses=[dict(row) for row in repository.list_statuses(db)],
    )


def _validate_policy_changes(db, payload: dict, *, partial: bool) -> tuple[dict[str, Any], list[str]]:
    changes: dict[str, Any] = {}
    errors: list[str] = []
    valid_actions = {row["code"] for row in repository.list_actions(db)} | {"*"}

    if not partial or "title" in payload:
        title = payload.get("title")
        if not isinstance(title, str) or not title.strip():
            errors.append("Название правила обязательно и должно быть непустой строкой.")
        elif len(title.strip()) > 160:
            errors.append("Название правила не должно превышать 160 символов.")
        else:
            changes["title"] = title.strip()

    if not partial or "description" in payload:
        description = payload.get("description", "")
        if not isinstance(description, str):
            errors.append("Описание должно быть строкой.")
        elif len(description.strip()) > 2000:
            errors.append("Описание не должно превышать 2000 символов.")
        else:
            changes["description"] = description.strip()

    if not partial or "effect" in payload:
        effect = payload.get("effect", "allow")
        if effect not in EFFECTS:
            errors.append("Эффект правила должен быть allow или deny.")
        else:
            changes["effect"] = effect

    if not partial or "action" in payload:
        action = payload.get("action")
        if not isinstance(action, str) or action not in valid_actions:
            errors.append("Выберите действие из справочника (или «*» для всех действий).")
        else:
            changes["action"] = action

    if not partial or "conditions" in payload:
        raw_conditions = payload.get("conditions", {})
        try:
            changes["conditions"] = normalize_conditions(raw_conditions)
        except PolicyValidationError as exc:
            errors.append(str(exc))

    if not partial or "enabled" in payload:
        enabled = payload.get("enabled", True)
        if not isinstance(enabled, bool):
            errors.append("Поле enabled должно быть логическим (true или false).")
        else:
            changes["enabled"] = enabled

    return changes, errors


@bp.post("/api/admin/policies")
def api_admin_create_policy():
    if g.get("user") is None:
        return _api_error("Требуется вход в систему.", 401)
    if not access.allowed("admin.policies.manage"):
        return _api_error("Недостаточно прав для создания политик.", 403)
    payload = _json_payload()
    if payload is None:
        return _api_error("Ожидается JSON-объект политики.", 400)
    db = get_db()
    changes, errors = _validate_policy_changes(db, payload, partial=False)
    if errors:
        return _api_error(" ".join(errors), 400)
    policy_id = repository.create_policy(db, **changes)
    row = repository.get_policy_row(db, policy_id)
    return jsonify(ok=True, policy=serialize_policy(row), message="Политика создана и уже действует."), 201


@bp.patch("/api/admin/policies/<int:policy_id>")
def api_admin_update_policy(policy_id: int):
    if g.get("user") is None:
        return _api_error("Требуется вход в систему.", 401)
    if not access.allowed("admin.policies.manage"):
        return _api_error("Недостаточно прав для изменения политик.", 403)
    payload = _json_payload()
    if payload is None:
        return _api_error("Ожидается JSON-объект с изменениями политики.", 400)
    db = get_db()
    existing = repository.get_policy_row(db, policy_id)
    if existing is None:
        return _api_error("Политика не найдена.", 404)
    changes, errors = _validate_policy_changes(db, payload, partial=True)
    if not changes and not errors:
        return _api_error("Не переданы поля для изменения.", 400)
    if errors:
        return _api_error(" ".join(errors), 400)
    repository.update_policy(db, policy_id, changes)
    row = repository.get_policy_row(db, policy_id)
    return jsonify(ok=True, policy=serialize_policy(row), message="Политика обновлена. Новые права действуют сразу.")


@bp.delete("/api/admin/policies/<int:policy_id>")
def api_admin_delete_policy(policy_id: int):
    if g.get("user") is None:
        return _api_error("Требуется вход в систему.", 401)
    if not access.allowed("admin.policies.manage"):
        return _api_error("Недостаточно прав для удаления политик.", 403)
    db = get_db()
    if repository.get_policy_row(db, policy_id) is None:
        return _api_error("Политика не найдена.", 404)
    repository.delete_policy(db, policy_id)
    return jsonify(ok=True, message="Политика удалена.")

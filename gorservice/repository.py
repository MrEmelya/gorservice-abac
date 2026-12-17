"""Запросы к хранилищу. Здесь нет проверок ролей — только чтение и запись."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any

from .abac import Policy, conditions_to_json, normalize_conditions

USER_SELECT = """
    SELECT u.id, u.login, u.full_name, u.position, u.role_id,
           u.department_id, u.district_id, u.is_active, u.created_at,
           r.code AS role_code, r.name AS role_name, r.description AS role_description,
           d.name AS department_name, dist.name AS district_name
    FROM users u
    JOIN roles r ON r.id = u.role_id
    LEFT JOIN departments d ON d.id = u.department_id
    LEFT JOIN districts dist ON dist.id = u.district_id
"""

REQUEST_SELECT = """
    SELECT r.id, r.title, r.description, r.address, r.priority,
           r.work_type_id, r.district_id, r.status, r.created_at, r.updated_at,
           wt.code AS work_type_code, wt.name AS work_type_name,
           wt.department_id AS department_id, d.name AS department_name,
           dist.name AS district_name,
           s.label AS status_label, s.tone AS status_tone, s.sort_order AS status_sort_order
    FROM requests r
    JOIN work_types wt ON wt.id = r.work_type_id
    JOIN departments d ON d.id = wt.department_id
    JOIN districts dist ON dist.id = r.district_id
    JOIN statuses s ON s.code = r.status
"""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def get_login_record(conn: sqlite3.Connection, login: str) -> sqlite3.Row | None:
    """Только данные, необходимые для проверки пароля."""

    return conn.execute(
        "SELECT id, password_hash, is_active FROM users WHERE login = ? COLLATE NOCASE",
        (login,),
    ).fetchone()


def get_user_by_id(conn: sqlite3.Connection, user_id: int) -> sqlite3.Row | None:
    return conn.execute(USER_SELECT + " WHERE u.id = ?", (user_id,)).fetchone()


def list_users(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(USER_SELECT + " ORDER BY u.id").fetchall()


def subject_attributes(user: Any) -> dict[str, Any]:
    """Атрибуты субъекта для движка. Их можно расширять без правки движка."""

    return {
        "user_id": user["id"],
        "role_code": user["role_code"],
        "department_id": user["department_id"],
        "district_id": user["district_id"],
    }


def request_attributes(request: Any) -> dict[str, Any]:
    """Атрибуты ресурса-заявки для движка."""

    return {
        "id": request["id"],
        "work_type_id": request["work_type_id"],
        "department_id": request["department_id"],
        "district_id": request["district_id"],
        "status": request["status"],
        "priority": request["priority"],
    }


def list_roles(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT id, code, name, description FROM roles ORDER BY id").fetchall()


def list_departments(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT id, name FROM departments ORDER BY id").fetchall()


def list_districts(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT id, name FROM districts ORDER BY id").fetchall()


def list_statuses(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT code, label, tone, sort_order FROM statuses ORDER BY sort_order").fetchall()


def list_actions(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT code, label, description, group_label, sort_order FROM actions ORDER BY sort_order, code"
    ).fetchall()


def list_transitions(conn: sqlite3.Connection, from_status: str | None = None) -> list[sqlite3.Row]:
    if from_status is None:
        return conn.execute(
            "SELECT * FROM workflow_transitions ORDER BY sort_order, id"
        ).fetchall()
    return conn.execute(
        "SELECT * FROM workflow_transitions WHERE from_status = ? ORDER BY sort_order, id",
        (from_status,),
    ).fetchall()


def list_requests(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(REQUEST_SELECT + " ORDER BY r.created_at DESC, r.id DESC").fetchall()


def get_request(conn: sqlite3.Connection, request_id: int) -> sqlite3.Row | None:
    return conn.execute(REQUEST_SELECT + " WHERE r.id = ?", (request_id,)).fetchone()


def get_request_history(conn: sqlite3.Connection, request_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        """SELECT e.id, e.request_id, e.from_status, e.to_status, e.created_at,
                  fs.label AS from_label, ts.label AS to_label,
                  u.full_name AS actor_name
           FROM request_events e
           JOIN statuses fs ON fs.code = e.from_status
           JOIN statuses ts ON ts.code = e.to_status
           LEFT JOIN users u ON u.id = e.actor_id
           WHERE e.request_id = ?
           ORDER BY e.id""",
        (request_id,),
    ).fetchall()


def load_policies(conn: sqlite3.Connection, enabled_only: bool = False) -> list[Policy]:
    sql = "SELECT * FROM policies"
    if enabled_only:
        sql += " WHERE enabled = 1"
    sql += " ORDER BY id"
    return [Policy.from_row(row) for row in conn.execute(sql).fetchall()]


def get_policy_row(conn: sqlite3.Connection, policy_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM policies WHERE id = ?", (policy_id,)).fetchone()


def create_policy(
    conn: sqlite3.Connection,
    *,
    title: str,
    description: str,
    effect: str,
    action: str,
    conditions: dict,
    enabled: bool = True,
) -> int:
    stamp = utc_now_iso()
    cursor = conn.execute(
        """INSERT INTO policies
           (title, description, effect, action, conditions, enabled, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            title, description, effect, action, conditions_to_json(conditions),
            1 if enabled else 0, stamp, stamp,
        ),
    )
    return int(cursor.lastrowid)


def update_policy(conn: sqlite3.Connection, policy_id: int, changes: dict[str, Any]) -> bool:
    allowed_columns = {"title", "description", "effect", "action", "conditions", "enabled"}
    update = {key: value for key, value in changes.items() if key in allowed_columns}
    if not update:
        return get_policy_row(conn, policy_id) is not None
    if "conditions" in update:
        update["conditions"] = conditions_to_json(normalize_conditions(update["conditions"]))
    for bool_column in ("enabled",):
        if bool_column in update:
            update[bool_column] = 1 if update[bool_column] else 0
    assignments = ", ".join(f"{column} = ?" for column in update)
    values = list(update.values()) + [utc_now_iso(), policy_id]
    cursor = conn.execute(
        f"UPDATE policies SET {assignments}, updated_at = ? WHERE id = ?",
        values,
    )
    return cursor.rowcount > 0


def delete_policy(conn: sqlite3.Connection, policy_id: int) -> bool:
    cursor = conn.execute("DELETE FROM policies WHERE id = ?", (policy_id,))
    return cursor.rowcount > 0


def update_user_attributes(
    conn: sqlite3.Connection,
    user_id: int,
    role_id: int,
    department_id: int | None,
    district_id: int | None,
) -> bool:
    cursor = conn.execute(
        "UPDATE users SET role_id = ?, department_id = ?, district_id = ? WHERE id = ?",
        (role_id, department_id, district_id, user_id),
    )
    return cursor.rowcount > 0

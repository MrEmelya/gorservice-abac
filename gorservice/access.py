"""Прикладной слой доступа: связывает пользователя, БД и универсальный движок."""

from __future__ import annotations

from flask import g

from .abac import Decision, evaluate
from .db import get_db
from .repository import load_policies, request_attributes, subject_attributes


def _policies() -> list:
    if "_abac_policies" not in g:
        g._abac_policies = load_policies(get_db(), enabled_only=True)
    return g._abac_policies


def decide(action: str, resource: dict | None = None, user=None, environment: dict | None = None) -> Decision:
    """Вычислить доступ текущего (или переданного) пользователя к действию."""

    user = user if user is not None else g.get("user")
    if user is None:
        return Decision(allowed=False, action=action, reason="Пользователь не аутентифицирован.")
    return evaluate(
        policies=_policies(),
        subject=subject_attributes(user),
        resource=resource or {},
        action=action,
        environment=environment or {},
    )


def allowed(action: str, resource: dict | None = None, user=None) -> bool:
    return decide(action, resource, user=user).allowed


def visible_requests(requests, user=None) -> list:
    """Оставить только заявки, на просмотр которых есть разрешение."""

    return [item for item in requests if allowed("request.view", request_attributes(item), user=user)]


def start_page(user) -> str:
    """Определить стартовую страницу по фактическим правам пользователя."""

    db = get_db()
    from .repository import list_requests  # локальный импорт, чтобы не было цикла

    requests = list_requests(db)
    if visible_requests(requests, user=user):
        return "requests_page"
    if allowed("admin.users.manage", user=user):
        return "employees_page"
    if allowed("admin.policies.manage", user=user):
        return "policies_page"
    return "requests_page"

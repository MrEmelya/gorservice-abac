"""Универсальный движок атрибутного контроля доступа (ABAC).

В этом модуле намеренно нет названий ролей, подразделений, районов или
статусов. Он ничего не знает о предметной области: получает атрибуты
субъекта и ресурса, действие и набор политик, а возвращает решение.

Правила хранятся в базе данных в виде JSON:

    {
      "subject":  {"role_code": {"eq": "executor"}},
      "resource": {"district_id": {"eq_subject": "district_id"}}
    }

Секция subject / resource / environment может отсутствовать, как и любой
атрибут внутри неё, — это означает «любое значение» (аналог *).
"""

from __future__ import annotations

import copy
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

SCOPES = ("subject", "resource", "environment")
SUPPORTED_OPERATORS = ("eq", "ne", "in", "not_in", "eq_subject")
EFFECTS = ("allow", "deny")


class PolicyValidationError(ValueError):
    """Условия или атрибуты политики не прошли проверку."""


@dataclass(frozen=True)
class Policy:
    """Одно правило доступа. Удобно как для движка, так и для API."""

    id: int | None
    title: str
    description: str
    effect: str
    action: str
    conditions: dict[str, Any] = field(default_factory=dict)
    enabled: bool = True

    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> Policy:
        return cls(
            id=row["id"],
            title=row["title"],
            description=row["description"],
            effect=row["effect"],
            action=row["action"],
            conditions=normalize_conditions(row["conditions"]),
            enabled=bool(row["enabled"]),
        )


@dataclass(frozen=True)
class Decision:
    """Результат вычисления доступа."""

    allowed: bool
    action: str
    allow_policies: tuple[str, ...] = ()
    deny_policies: tuple[str, ...] = ()
    reason: str = ""

    @property
    def allowed_by(self) -> tuple[str, ...]:
        return self.allow_policies

    @property
    def denied_by(self) -> tuple[str, ...]:
        return self.deny_policies


def _is_scalar(value: Any) -> bool:
    return isinstance(value, (str, int, float, bool))


def _check_operator(scope: str, attr: str, operator: str, value: Any) -> None:
    where = f"{scope}.{attr}"
    if operator not in SUPPORTED_OPERATORS:
        raise PolicyValidationError(
            f"Неизвестный оператор «{operator}» в условии {where}. "
            f"Доступны: {', '.join(SUPPORTED_OPERATORS)}."
        )
    if operator in ("eq", "ne"):
        if value is None or not _is_scalar(value):
            raise PolicyValidationError(
                f"Оператор {operator} в условии {where} ожидает строку, число или логическое значение."
            )
    elif operator in ("in", "not_in"):
        if not isinstance(value, (list, tuple)) or not value or not all(_is_scalar(v) for v in value):
            raise PolicyValidationError(
                f"Оператор {operator} в условии {where} ожидает непустой список значений."
            )
    elif operator == "eq_subject" and (not isinstance(value, str) or not value.strip()):
        raise PolicyValidationError(
            f"Оператор eq_subject в условии {where} ожидает имя атрибута субъекта."
        )


def normalize_conditions(raw: str | Mapping[str, Any] | None) -> dict[str, Any]:
    """Проверить и вернуть копию условий политики.

    Принимает JSON-строку или уже разобранный словарь. Пустой словарь —
    корректное правило без ограничений (любой субъект и любой ресурс).
    """

    if raw is None:
        return {}
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise PolicyValidationError(f"Условия политики — некорректный JSON: {exc.msg}.") from exc
    else:
        parsed = raw
    if not isinstance(parsed, Mapping):
        raise PolicyValidationError("Условия политики должны быть JSON-объектом.")

    unknown_scopes = set(parsed) - set(SCOPES)
    if unknown_scopes:
        raise PolicyValidationError(
            "Неизвестные секции условий: " + ", ".join(sorted(map(str, unknown_scopes))) + "."
        )

    normalized: dict[str, Any] = {}
    for scope in SCOPES:
        if scope not in parsed:
            continue
        section = parsed[scope]
        if not isinstance(section, Mapping):
            raise PolicyValidationError(f"Секция {scope} должна быть объектом «атрибут: условие».")
        if not section:
            continue
        normalized[scope] = {}
        for attr, operators in section.items():
            if not isinstance(attr, str) or not attr.strip():
                raise PolicyValidationError(f"Имя атрибута в секции {scope} должно быть непустой строкой.")
            if not isinstance(operators, Mapping) or not operators:
                raise PolicyValidationError(
                    f"Условие для {scope}.{attr} должно быть объектом хотя бы с одним оператором."
                )
            normalized[scope][attr] = {}
            for operator, value in operators.items():
                if not isinstance(operator, str):
                    raise PolicyValidationError(f"Оператор для {scope}.{attr} должен быть строкой.")
                _check_operator(scope, attr, operator, value)
                normalized[scope][attr][operator] = copy.deepcopy(value)
    return normalized


def conditions_to_json(conditions: Mapping[str, Any]) -> str:
    """Канонический вид условий для хранения в SQLite."""

    return json.dumps(normalize_conditions(conditions), ensure_ascii=False, separators=(",", ":"))


def _same_value(left: Any, right: Any) -> bool:
    # В Python True == 1; для атрибутов доступа это разные значения.
    if isinstance(left, bool) != isinstance(right, bool):
        return False
    return left == right


_MISSING = object()


def _operator_holds(
    operator: str,
    expected: Any,
    actual: Any,
    subject: Mapping[str, Any],
) -> bool:
    present = actual is not _MISSING and actual is not None
    if operator == "eq":
        return present and _same_value(actual, expected)
    if operator == "ne":
        # Отсутствующий атрибут не должен удовлетворять отрицательному условию:
        # иначе правило с ne случайно открывало бы доступ «пустым» субъектам.
        return present and not _same_value(actual, expected)
    if operator == "in":
        return present and any(_same_value(actual, option) for option in expected)
    if operator == "not_in":
        return present and not any(_same_value(actual, option) for option in expected)
    if operator == "eq_subject":
        reference = subject.get(expected, _MISSING)
        return (
            present
            and reference is not _MISSING
            and reference is not None
            and _same_value(actual, reference)
        )
    # Сюда можно попасть только при вызове движка в обход normalize_conditions.
    raise PolicyValidationError(f"Неподдерживаемый оператор: {operator}")


def conditions_match(
    conditions: Mapping[str, Any],
    subject: Mapping[str, Any],
    resource: Mapping[str, Any],
    environment: Mapping[str, Any] | None = None,
) -> bool:
    """Проверить, что ВСЕ условия политики истинны (логическое И)."""

    environment = environment or {}
    actual_scopes: dict[str, Mapping[str, Any]] = {
        "subject": subject,
        "resource": resource,
        "environment": environment,
    }
    for scope, section in conditions.items():
        attributes = actual_scopes.get(scope, {})
        for attr, operators in section.items():
            actual = attributes.get(attr, _MISSING)
            for operator, expected in operators.items():
                if not _operator_holds(operator, expected, actual, subject):
                    return False
    return True


def evaluate(
    policies: Iterable[Policy],
    subject: Mapping[str, Any],
    resource: Mapping[str, Any],
    action: str,
    environment: Mapping[str, Any] | None = None,
) -> Decision:
    """Вычислить доступ.

    Семантика:
      * политика подходит, если включена, её action совпадает с действием
        (или равен «*») и все условия выполнены;
      * хотя бы одна подходящая allow-политика разрешает действие;
      * любая подходящая deny-политика запрещает его (запрет приоритетнее);
      * нет разрешающих политик — доступ запрещён по умолчанию.
    """

    environment = environment or {}
    allowed_by: list[str] = []
    denied_by: list[str] = []
    for policy in policies:
        if not policy.enabled:
            continue
        if policy.action not in (action, "*"):
            continue
        if not conditions_match(policy.conditions, subject, resource, environment):
            continue
        label = policy.title or (f"Политика #{policy.id}" if policy.id is not None else "Без названия")
        if policy.effect == "deny":
            denied_by.append(label)
        else:
            allowed_by.append(label)

    if denied_by:
        return Decision(
            allowed=False,
            action=action,
            allow_policies=tuple(allowed_by),
            deny_policies=tuple(denied_by),
            reason="Запрещено политикой: " + "; ".join(denied_by),
        )
    if allowed_by:
        return Decision(
            allowed=True,
            action=action,
            allow_policies=tuple(allowed_by),
            reason="Разрешено политикой: " + "; ".join(allowed_by),
        )
    return Decision(
        allowed=False,
        action=action,
        reason="Нет разрешающей политики — доступ запрещён по умолчанию.",
    )

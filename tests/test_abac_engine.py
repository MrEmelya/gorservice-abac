"""Модульные тесты универсального ABAC-движка (без Flask и базы данных)."""

from __future__ import annotations

import pytest

from gorservice.abac import (
    Policy,
    PolicyValidationError,
    conditions_match,
    conditions_to_json,
    evaluate,
    normalize_conditions,
)


def make_policy(effect="allow", action="request.view", conditions=None, enabled=True, title="Правило", id_=1):
    return Policy(
        id=id_,
        title=title,
        description="",
        effect=effect,
        action=action,
        conditions=normalize_conditions(conditions or {}),
        enabled=enabled,
    )


def test_empty_conditions_mean_any_subject_and_resource():
    policy = make_policy()
    decision = evaluate([policy], subject={}, resource={}, action="request.view")
    assert decision.allowed is True
    assert decision.allow_policies == ("Правило",)


def test_default_deny_when_no_policy_matches():
    decision = evaluate([], subject={"role_code": "executor"}, resource={"status": "created"}, action="request.view")
    assert decision.allowed is False
    assert "по умолчанию" in decision.reason


def test_disabled_policy_is_ignored():
    policy = make_policy(enabled=False)
    assert evaluate([policy], {}, {}, "request.view").allowed is False


def test_action_must_match_or_be_wildcard():
    view_policy = make_policy(action="request.view")
    wildcard_policy = make_policy(action="*", title="Любое действие")

    assert evaluate([view_policy], {}, {}, "request.confirm").allowed is False
    assert evaluate([wildcard_policy], {}, {}, "request.confirm").allowed is True


def test_all_conditions_inside_policy_are_combined_with_and():
    conditions = {
        "subject": {"role_code": {"eq": "executor"}},
        "resource": {
            "department_id": {"eq_subject": "department_id"},
            "district_id": {"eq_subject": "district_id"},
            "status": {"in": ["created", "in_progress"]},
        },
    }
    policy = make_policy(conditions=conditions)
    subject = {"role_code": "executor", "department_id": 1, "district_id": 1}
    resource = {"department_id": 1, "district_id": 1, "status": "created"}

    assert evaluate([policy], subject, resource, "request.view").allowed is True

    # Достаточно не совпасть одному условию — правило не подходит.
    assert evaluate([policy], subject, {**resource, "district_id": 2}, "request.view").allowed is False
    assert evaluate([policy], subject, {**resource, "department_id": 2}, "request.view").allowed is False
    assert evaluate([policy], subject, {**resource, "status": "completed"}, "request.view").allowed is False
    assert evaluate([policy], {**subject, "role_code": "head"}, resource, "request.view").allowed is False


def test_eq_subject_does_not_match_when_attribute_is_missing_on_either_side():
    policy = make_policy(
        conditions={"resource": {"district_id": {"eq_subject": "district_id"}}}
    )
    # У руководителя района нет атрибута district_id, и у заявки он тоже может быть None.
    assert evaluate([policy], {"role_code": "head"}, {"district_id": None}, "request.view").allowed is False
    assert evaluate([policy], {"role_code": "head"}, {}, "request.view").allowed is False
    assert evaluate([policy], {"role_code": "head"}, {"district_id": 1}, "request.view").allowed is False
    # Совпадение есть только когда атрибут реально задан с обеих сторон.
    assert evaluate([policy], {"district_id": 1}, {"district_id": 1}, "request.view").allowed is True


def test_deny_overrides_allow_regardless_of_order():
    allow = make_policy(title="Разрешение", id_=1)
    deny = make_policy(effect="deny", title="Запрет", id_=2)

    decision = evaluate([allow, deny], {}, {}, "request.view")
    assert decision.allowed is False
    assert decision.allow_policies == ("Разрешение",)
    assert decision.deny_policies == ("Запрет",)
    assert "Запрет" in decision.reason

    # Порядок правил не влияет на приоритет запрета.
    assert evaluate([deny, allow], {}, {}, "request.view").allowed is False


def test_allow_policy_not_matching_does_not_grant_access():
    policy = make_policy(conditions={"subject": {"role_code": {"eq": "head"}}})
    assert evaluate([policy], {"role_code": "executor"}, {}, "request.view").allowed is False


@pytest.mark.parametrize(
    ("operator", "expected", "actual", "result"),
    [
        ("eq", "created", "created", True),
        ("eq", "created", "completed", False),
        ("eq", 1, 1, True),
        ("eq", 1, True, False),
        ("ne", "created", "completed", True),
        ("ne", "created", "created", False),
        ("in", ["created", "in_progress"], "in_progress", True),
        ("in", ["created", "in_progress"], "completed", False),
        ("not_in", ["confirmed"], "completed", True),
        ("not_in", ["confirmed"], "confirmed", False),
    ],
)
def test_scalar_operators(operator, expected, actual, result):
    conditions = normalize_conditions({"resource": {"status": {operator: expected}}})
    assert conditions_match(conditions, {"role_code": "executor"}, {"status": actual}) is result


@pytest.mark.parametrize("operator", ["eq", "ne", "in", "not_in"])
def test_missing_or_none_attribute_never_satisfies_constraint(operator):
    """Пропущенный атрибут не должен случайно проходить отрицательное условие."""

    expected = ["completed"] if operator in ("in", "not_in") else "completed"
    conditions = normalize_conditions({"resource": {"status": {operator: expected}}})
    assert conditions_match(conditions, {"role_code": "executor"}, {}) is False
    assert conditions_match(conditions, {"role_code": "executor"}, {"status": None}) is False


def test_multiple_operators_for_one_attribute_are_combined_with_and():
    conditions = normalize_conditions(
        {"resource": {"status": {"in": ["created", "in_progress"], "ne": "completed"}}}
    )
    assert conditions_match(conditions, {}, {"status": "created"}) is True
    assert conditions_match(conditions, {}, {"status": "completed"}) is False


def test_missing_scope_inside_conditions_is_wildcard():
    policy = make_policy(
        conditions={"resource": {"department_id": {"eq": 1}}}
    )
    assert evaluate([policy], {"role_code": "anyone"}, {"department_id": 1}, "request.view").allowed is True
    assert evaluate([policy], {"role_code": "anyone"}, {"department_id": 2}, "request.view").allowed is False


@pytest.mark.parametrize(
    "raw",
    [
        "{not valid json",
        "[]",
        {"unknown": {"x": {"eq": 1}}},
        {"subject": []},
        {"subject": {"role_code": {}}},
        {"subject": {"role_code": {"contains": "head"}}},
        {"subject": {"role_code": {"eq": None}}},
        {"subject": {"role_code": {"eq": ["head"]}}},
        {"subject": {"role_code": {"in": []}}},
        {"subject": {"role_code": {"in": "head"}}},
        {"subject": {"role_code": {"in": ["head", None]}}},
        {"subject": {"role_code": {"eq_subject": ""}}},
        {"subject": {"role_code": {"eq_subject": 123}}},
    ],
)
def test_invalid_policy_conditions_are_rejected(raw):
    with pytest.raises(PolicyValidationError):
        normalize_conditions(raw)


def test_conditions_roundtrip_and_empty_scopes_are_dropped():
    source = {
        "subject": {"role_code": {"eq": "executor"}},
        "resource": {"department_id": {"eq_subject": "department_id"}, "status": {"in": ["created"]}},
        "environment": {},
    }
    normalized = normalize_conditions(source)
    assert "environment" not in normalized
    restored = normalize_conditions(conditions_to_json(normalized))
    assert restored == normalized
    # Возвращается копия: изменение результата не меняет исходный словарь.
    normalized["subject"]["role_code"]["eq"] = "head"
    assert source["subject"]["role_code"]["eq"] == "executor"


def test_normalization_accepts_policy_conditions_as_json_text():
    conditions = normalize_conditions('{"subject": {"role_code": {"eq": "inspector"}}}')
    assert conditions == {"subject": {"role_code": {"eq": "inspector"}}}

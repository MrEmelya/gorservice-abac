"""Изменение атрибутов и политик через администратора без правки кода и перезапуска."""

from __future__ import annotations

from conftest import by_id, visible_items


def _all_users(admin_client):
    response = admin_client.get("/api/admin/users")
    assert response.status_code == 200
    return response.get_json()


# ---------------------------------------------------------------------------
# Атрибуты сотрудника
# ---------------------------------------------------------------------------


def test_changing_executor_department_changes_visible_requests_immediately(app, admin_client, find_user, login):
    petrov = app.test_client()
    login(petrov, "petrov")
    assert set(by_id(petrov)) == {1001, 1002, 1003}

    employee = find_user("petrov")
    change = admin_client.patch(
        f"/api/admin/users/{employee['id']}",
        json={"role_id": employee["role"]["id"], "department_id": 2, "district_id": employee["district"]["id"]},
    )
    assert change.status_code == 200
    assert change.get_json()["user"]["department"]["name"] == "Служба освещения"

    # Сессия Петрова та же: заново входить не нужно.
    after = by_id(petrov)
    assert set(after) == {1011, 1012, 1013}
    assert {item["work_type"]["name"] for item in after.values()} == {"Ремонт уличного освещения"}
    # В Центральном районе у освещения две доступные для действий заявки и одна выполненная.
    assert after[1012]["actions"][0]["to_status"] == "in_progress"
    assert after[1013]["actions"][0]["to_status"] == "completed"
    assert after[1011]["actions"] == []

    # Возвращаем подразделение — возвращается и прежняя выборка.
    restore = admin_client.patch(
        f"/api/admin/users/{employee['id']}",
        json={"role_id": employee["role"]["id"], "department_id": 1, "district_id": employee["district"]["id"]},
    )
    assert restore.status_code == 200
    assert set(by_id(petrov)) == {1001, 1002, 1003}


def test_changing_executor_district_changes_visible_requests_immediately(app, admin_client, find_user, login):
    petrov = app.test_client()
    login(petrov, "petrov")
    employee = find_user("petrov")

    change = admin_client.patch(
        f"/api/admin/users/{employee['id']}",
        json={"role_id": employee["role"]["id"], "department_id": 1, "district_id": 2},
    )
    assert change.status_code == 200
    viewed = by_id(petrov)
    assert set(viewed) == {1004, 1005}
    assert {item["district"]["name"] for item in viewed.values()} == {"Северный"}
    # Заявка 1004 создана в Северном районе — Петров теперь может взять её в работу.
    assert viewed[1004]["actions"][0]["label"] == "Взять в работу"


def test_changing_role_applies_policies_of_new_role(app, admin_client, find_user, login):
    petrov = app.test_client()
    login(petrov, "petrov")
    employee = find_user("petrov")
    users_data = _all_users(admin_client)
    inspector_role = next(role for role in users_data["roles"] if role["code"] == "inspector")

    change = admin_client.patch(
        f"/api/admin/users/{employee['id']}",
        json={"role_id": inspector_role["id"], "department_id": 1, "district_id": 1},
    )
    assert change.status_code == 200

    after = by_id(petrov)
    # Теперь действуют правила проверяющего: только выполненные заявки Центрального района.
    assert set(after) == {1003, 1011, 1021}
    assert all(item["actions"][0]["to_status"] == "confirmed" for item in after.values())
    assert all(item["status"]["code"] == "completed" for item in after.values())


def test_empty_subject_attribute_is_not_a_wildcard(app, admin_client, find_user, login):
    novikova = app.test_client()
    login(novikova, "novikova")
    assert set(by_id(novikova)) == {1018}

    employee = find_user("novikova")
    remove_district = admin_client.patch(
        f"/api/admin/users/{employee['id']}",
        json={"role_id": employee["role"]["id"], "department_id": None, "district_id": None},
    )
    assert remove_district.status_code == 200
    # Район не задан — условию «район заявки = район сотрудника» нечего совпасть.
    assert visible_items(novikova) == []

    # Достаточно вернуть атрибут — доступ снова появится в той же сессии.
    restore = admin_client.patch(
        f"/api/admin/users/{employee['id']}",
        json={"role_id": employee["role"]["id"], "department_id": None, "district_id": 2},
    )
    assert restore.status_code == 200
    assert set(by_id(novikova)) == {1018}


def test_user_management_api_requires_permission(app, login):
    anonymous = app.test_client()
    assert anonymous.get("/api/admin/users").status_code == 401
    assert anonymous.patch("/api/admin/users/5", json={"district_id": 2}).status_code == 401

    petrov = app.test_client()
    login(petrov, "petrov")
    assert petrov.get("/api/admin/users").status_code == 403
    response = petrov.patch("/api/admin/users/5", json={"department_id": 2})
    assert response.status_code == 403


def test_user_update_validation(app, admin_client, find_user):
    employee = find_user("petrov")
    url = f"/api/admin/users/{employee['id']}"

    assert admin_client.patch(url, json={}).status_code == 400
    assert admin_client.patch(url, json={"role_id": None}).status_code == 400
    assert admin_client.patch(url, json={"role_id": 99999}).status_code == 400
    assert admin_client.patch(url, json={"department_id": 99999}).status_code == 400
    assert admin_client.patch(url, json={"district_id": "abc"}).status_code == 400
    assert admin_client.patch("/api/admin/users/99999", json={"district_id": 1}).status_code == 404

    # После ошибочных запросов атрибуты не изменились.
    unchanged = find_user("petrov")
    assert unchanged["department"]["name"] == "Дорожная служба"
    assert unchanged["district"]["name"] == "Центральный"


# ---------------------------------------------------------------------------
# Политики
# ---------------------------------------------------------------------------


def test_disabling_and_enabling_policy_changes_actions_and_enforcement(app, admin_client, find_policy, login):
    policy = find_policy("request.change_status", "Исполнитель меняет")
    url = f"/api/admin/policies/{policy['id']}"
    petrov = app.test_client()
    login(petrov, "petrov")

    assert any(item["actions"] for item in visible_items(petrov))
    changed = admin_client.patch(url, json={"enabled": False})
    assert changed.status_code == 200
    assert changed.get_json()["policy"]["enabled"] is False

    # Права изменились сразу: кнопок действий нет, сервер тоже отказывает.
    assert all(item["actions"] == [] for item in visible_items(petrov))
    denied = petrov.patch("/api/requests/1001/status", json={"to_status": "in_progress"})
    assert denied.status_code == 403
    assert by_id(petrov)[1001]["status"]["code"] == "created"

    enabled = admin_client.patch(url, json={"enabled": True})
    assert enabled.status_code == 200
    assert by_id(petrov)[1001]["actions"][0]["label"] == "Взять в работу"
    allowed = petrov.patch("/api/requests/1001/status", json={"to_status": "in_progress"})
    assert allowed.status_code == 200


def test_editing_policy_conditions_changes_visibility_without_restart(app, admin_client, find_policy, login):
    policy = find_policy("request.view", "Проверяющий видит")
    morozova = app.test_client()
    login(morozova, "morozova")
    assert set(by_id(morozova)) == {1003, 1011, 1021}

    response = admin_client.patch(
        f"/api/admin/policies/{policy['id']}",
        json={
            "conditions": {
                "subject": {"role_code": {"eq": "inspector"}},
                "resource": {
                    "district_id": {"eq_subject": "district_id"},
                    "status": {"in": ["confirmed"]},
                },
            }
        },
    )
    assert response.status_code == 200
    updated = response.get_json()["policy"]
    assert updated["conditions"]["resource"]["status"] == {"in": ["confirmed"]}
    # В Центральном районе нет подтверждённых заявок — проверяющему теперь ничего не видно.
    assert visible_items(morozova) == []


def test_added_allow_policy_grants_access_and_delete_revokes_it(app, admin_client, login):
    morozova = app.test_client()
    login(morozova, "morozova")
    assert len(visible_items(morozova)) == 3

    created = admin_client.post(
        "/api/admin/policies",
        json={
            "title": "Тест: проверяющий видит все заявки",
            "description": "Временное разрешающее правило",
            "effect": "allow",
            "action": "request.view",
            "enabled": True,
            "conditions": {"subject": {"role_code": {"eq": "inspector"}}},
        },
    )
    assert created.status_code == 201
    new_policy = created.get_json()["policy"]
    assert new_policy["conditions"] == {"subject": {"role_code": {"eq": "inspector"}}}

    all_items = visible_items(morozova)
    # Новое разрешение складывается с прежними: видны все 23 заявки города.
    assert len(all_items) == 23
    # А вот подтверждать по-прежнему можно только выполненные заявки своего района.
    confirm_actions = sum(len(item["actions"]) for item in all_items)
    assert confirm_actions == 3
    assert all(item["actions"] == [] for item in all_items if item["status"]["code"] != "completed")

    deleted = admin_client.delete(f"/api/admin/policies/{new_policy['id']}")
    assert deleted.status_code == 200
    assert len(visible_items(morozova)) == 3
    assert admin_client.delete(f"/api/admin/policies/{new_policy['id']}").status_code == 404


def test_deny_policy_overrides_allow_and_blocks_access(app, admin_client, login):
    petrov = app.test_client()
    login(petrov, "petrov")
    assert set(by_id(petrov)) == {1001, 1002, 1003}

    created = admin_client.post(
        "/api/admin/policies",
        json={
            "title": "Тест: запретить исполнителям просмотр",
            "description": "",
            "effect": "deny",
            "action": "request.view",
            "enabled": True,
            "conditions": {"subject": {"role_code": {"eq": "executor"}}},
        },
    )
    assert created.status_code == 201
    deny_id = created.get_json()["policy"]["id"]
    assert visible_items(petrov) == []

    # Запрет не должен влиять на другие роли.
    orlov = app.test_client()
    login(orlov, "orlov")
    assert len(visible_items(orlov)) == 7

    assert admin_client.delete(f"/api/admin/policies/{deny_id}").status_code == 200
    assert set(by_id(petrov)) == {1001, 1002, 1003}


def test_deny_policy_blocks_action_while_filtering_buttons(app, admin_client, find_policy, login):
    petrov = app.test_client()
    login(petrov, "petrov")
    original = find_policy("request.change_status", "Исполнитель меняет")
    original_conditions = original["conditions"]

    created = admin_client.post(
        "/api/admin/policies",
        json={
            "title": "Тест: запретить смену статуса в Центральном районе",
            "effect": "deny",
            "action": "request.change_status",
            "conditions": {"resource": {"district_id": {"eq": 1}}},
        },
    )
    assert created.status_code == 201
    deny_id = created.get_json()["policy"]["id"]

    assert all(item["actions"] == [] for item in visible_items(petrov))
    response = petrov.patch("/api/requests/1001/status", json={"to_status": "in_progress"})
    assert response.status_code == 403
    assert response.get_json()["action"] == "request.change_status"

    admin_client.delete(f"/api/admin/policies/{deny_id}")
    assert by_id(petrov)[1001]["actions"][0]["label"] == "Взять в работу"
    assert original_conditions == admin_client.get("/api/admin/policies").get_json()["policies"][2]["conditions"]


def test_policy_crud_validation_and_permissions(app, admin_client, login):
    before = admin_client.get("/api/admin/policies").get_json()["policies"]
    before_count = len(before)

    invalid_payloads = [
        {"action": "request.view"},  # нет названия
        {"title": "   ", "action": "request.view"},
        {"title": "Тест", "action": "unknown.action"},
        {"title": "Тест", "action": "request.view", "effect": "maybe"},
        {"title": "Тест", "action": "request.view", "enabled": "yes"},
        {"title": "Тест", "action": "request.view", "conditions": {"subject": {"role_code": {"contains": "head"}}}},
        {"title": "Тест", "action": "request.view", "conditions": {"subject": {"role_code": {"eq": None}}}},
        {"title": "Тест", "action": "request.view", "conditions": {"resource": {"status": {"in": []}}}},
        {"title": "Тест", "action": "request.view", "conditions": []},
    ]
    for payload in invalid_payloads:
        response = admin_client.post("/api/admin/policies", json=payload)
        assert response.status_code == 400, payload

    assert len(admin_client.get("/api/admin/policies").get_json()["policies"]) == before_count

    policy_id = before[0]["id"]
    assert admin_client.patch(f"/api/admin/policies/{policy_id}", json={}).status_code == 400
    assert admin_client.patch(f"/api/admin/policies/{policy_id}", json={"effect": "maybe"}).status_code == 400
    assert admin_client.patch(f"/api/admin/policies/{policy_id}", json={"conditions": "[]"}).status_code == 400
    assert admin_client.patch("/api/admin/policies/99999", json={"enabled": False}).status_code == 404
    assert admin_client.delete("/api/admin/policies/99999").status_code == 404

    petrov = app.test_client()
    login(petrov, "petrov")
    assert petrov.get("/api/admin/policies").status_code == 403
    assert petrov.post("/api/admin/policies", json={"title": "Нельзя", "action": "request.view"}).status_code == 403
    assert petrov.patch(f"/api/admin/policies/{policy_id}", json={"enabled": False}).status_code == 403
    assert petrov.delete(f"/api/admin/policies/{policy_id}").status_code == 403

    # Ни одна из отклонённых операций не изменила число правил.
    assert len(admin_client.get("/api/admin/policies").get_json()["policies"]) == before_count

"""Сценарии предметной области: что видит и может каждая роль."""

from __future__ import annotations

import pytest
from conftest import by_id, visible_items

ROAD_IDS = set(range(1001, 1008))
LIGHT_IDS = set(range(1011, 1019))
GREEN_IDS = set(range(1021, 1029))
ALL_IDS = ROAD_IDS | LIGHT_IDS | GREEN_IDS


def test_seed_contains_three_work_types_four_statuses_and_23_requests(app, login):
    for username, expected_ids in (("orlov", ROAD_IDS), ("sokolova", LIGHT_IDS), ("belova", GREEN_IDS)):
        test_client = app.test_client()
        login(test_client, username)
        assert set(by_id(test_client)) == expected_ids

    assert len(ALL_IDS) == 23


@pytest.mark.parametrize(
    ("username", "expected_ids"),
    [
        ("orlov", ROAD_IDS),                 # руководитель дорожной службы — весь город
        ("sokolova", LIGHT_IDS),             # руководитель службы освещения
        ("belova", GREEN_IDS),               # руководитель службы озеленения
        ("petrov", {1001, 1002, 1003}),      # исполнитель: дороги, Центральный район
        ("smirnov", {1004, 1005}),           # исполнитель: дороги, Северный район
        ("kuznetsova", {1011, 1012, 1013}),  # исполнитель: освещение, Центральный
        ("volkov", {1024, 1025, 1027}),      # исполнитель: озеленение, Южный район
        ("morozova", {1003, 1011, 1021}),    # проверяющий: все виды работ, только выполненные
        ("lebedev", {1015, 1027}),           # проверяющий Южного района
        ("novikova", {1018}),                # проверяющий Северного района
    ],
)
def test_visibility_depends_on_subject_and_resource_attributes(app, login, username, expected_ids):
    test_client = app.test_client()
    login(test_client, username)
    assert set(by_id(test_client)) == expected_ids


def test_head_can_only_view_and_sees_all_statuses_any_district(app, login):
    test_client = app.test_client()
    login(test_client, "orlov")
    items = by_id(test_client)

    assert {item["status"]["code"] for item in items.values()} == {"created", "in_progress", "completed", "confirmed"}
    assert {item["district"]["name"] for item in items.values()} == {"Центральный", "Северный", "Южный", "Западный"}
    assert all(item["actions"] == [] for item in items.values())


def test_executor_actions_are_calculated_for_each_available_request(app, login):
    test_client = app.test_client()
    login(test_client, "petrov")
    items = by_id(test_client)

    # Созданную заявку можно взять в работу.
    assert items[1001]["status"]["code"] == "created"
    assert items[1001]["actions"] == [
        {"to_status": "in_progress", "to_label": "В работе", "label": "Взять в работу", "tone": "primary"}
    ]
    # Заявку в работе можно завершить.
    assert items[1002]["status"]["code"] == "in_progress"
    assert items[1002]["actions"] == [
        {"to_status": "completed", "to_label": "Выполнена", "label": "Завершить", "tone": "finish"}
    ]
    # Выполненную заявку исполнитель видит, но изменить уже не может.
    assert items[1003]["status"]["code"] == "completed"
    assert items[1003]["actions"] == []


@pytest.mark.parametrize("username", ["morozova", "lebedev", "novikova"])
def test_inspector_sees_only_completed_requests_with_confirm_button(app, login, username):
    test_client = app.test_client()
    login(test_client, username)
    items = visible_items(test_client)

    assert items
    assert {item["status"]["code"] for item in items} == {"completed"}
    for item in items:
        assert item["actions"] == [
            {"to_status": "confirmed", "to_label": "Подтверждена", "label": "Подтвердить", "tone": "confirm"}
        ]


def test_inspector_sees_any_work_type_inside_own_district_only(app, login):
    test_client = app.test_client()
    login(test_client, "morozova")
    items = by_id(test_client)

    # В Центральном районе выполнены заявки всех трёх видов работ.
    assert {item["work_type"]["name"] for item in items.values()} == {
        "Ремонт дорожного покрытия",
        "Ремонт уличного освещения",
        "Уход за зелёными насаждениями",
    }
    assert {item["district"]["name"] for item in items.values()} == {"Центральный"}
    # Подтверждённые заявки Центрального района проверяющему уже не показываются.
    assert not ({1006, 1017, 1028} & set(items))


def test_administrator_has_no_implicit_request_access(client, login):
    login(client, "admin")
    response = client.get("/api/requests")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["user"]["login"] == "admin"
    assert payload["user"]["role"]["code"] == "admin"
    assert payload["user"]["department"] is None
    assert payload["user"]["district"] is None
    assert {key: payload[key] for key in ("items", "statuses", "total")} == {
        "items": [],
        "statuses": [
            {"code": "created", "label": "Создана", "tone": "new", "count": 0},
            {"code": "in_progress", "label": "В работе", "tone": "work", "count": 0},
            {"code": "completed", "label": "Выполнена", "tone": "done", "count": 0},
            {"code": "confirmed", "label": "Подтверждена", "tone": "ok", "count": 0},
        ],
        "total": 0,
    }


# ---------------------------------------------------------------------------
# Проверка действий на сервере: кнопки в интерфейсе — не единственная защита
# ---------------------------------------------------------------------------


def test_executor_changes_statuses_step_by_step(app, login):
    test_client = app.test_client()
    login(test_client, "petrov")

    response = test_client.patch("/api/requests/1001/status", json={"to_status": "in_progress"})
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["ok"] is True
    assert payload["request"]["status"]["code"] == "in_progress"
    assert payload["request"]["actions"][0]["to_status"] == "completed"
    assert "В работе" in payload["message"]

    response = test_client.patch("/api/requests/1001/status", json={"to_status": "completed"})
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["request"]["status"]["code"] == "completed"
    assert payload["request"]["actions"] == []

    # Подтверждать заявку исполнитель не вправе.
    response = test_client.patch("/api/requests/1001/status", json={"to_status": "confirmed"})
    assert response.status_code == 403
    assert response.get_json()["action"] == "request.confirm"
    assert by_id(test_client)[1001]["status"]["code"] == "completed"


def test_executor_cannot_change_foreign_department_or_district(app, login):
    test_client = app.test_client()
    login(test_client, "petrov")

    # Заявка другого подразделения в том же районе.
    response = test_client.patch("/api/requests/1012/status", json={"to_status": "in_progress"})
    assert response.status_code == 403
    # Заявка того же подразделения, но другого района.
    response = test_client.patch("/api/requests/1004/status", json={"to_status": "in_progress"})
    assert response.status_code == 403

    # Состояние не изменилось.
    assert 1012 not in by_id(test_client)
    smirnov = app.test_client()
    login(smirnov, "smirnov")
    assert by_id(smirnov)[1004]["status"]["code"] == "created"


def test_head_view_rights_do_not_allow_status_changes(app, login):
    test_client = app.test_client()
    login(test_client, "orlov")
    response = test_client.patch("/api/requests/1001/status", json={"to_status": "in_progress"})
    assert response.status_code == 403
    assert by_id(test_client)[1001]["status"]["code"] == "created"


def test_inspector_confirms_completed_request_in_own_district(app, login):
    test_client = app.test_client()
    login(test_client, "morozova")
    assert 1003 in by_id(test_client)

    response = test_client.patch("/api/requests/1003/status", json={"to_status": "confirmed"})
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["ok"] is True
    assert payload["request"] is None  # подтверждённая заявка больше не доступна проверяющему
    assert "Подтверждена" in payload["message"]

    # В выборке проверяющего заявки больше нет, но остальные выполненные он по-прежнему видит.
    remaining = by_id(test_client)
    assert 1003 not in remaining
    assert set(remaining) == {1011, 1021}

    # Руководитель отдела по-прежнему видит заявку, уже со статусом «Подтверждена».
    head_office = app.test_client()
    login(head_office, "orlov")
    assert by_id(head_office)[1003]["status"]["code"] == "confirmed"

    # Повторно подтвердить её нельзя: из статуса confirmed нет перехода.
    again = test_client.patch("/api/requests/1003/status", json={"to_status": "confirmed"})
    assert again.status_code == 409


def test_inspector_cannot_confirm_created_or_foreign_request(app, login):
    test_client = app.test_client()
    login(test_client, "morozova")

    # Созданную заявку подтверждать нельзя: перехода из created в confirmed нет.
    response = test_client.patch("/api/requests/1001/status", json={"to_status": "confirmed"})
    assert response.status_code == 409
    executor = app.test_client()
    login(executor, "petrov")
    assert by_id(executor)[1001]["status"]["code"] == "created"

    # Выполненная заявка в чужом (Южном) районе недоступна.
    response = test_client.patch("/api/requests/1015/status", json={"to_status": "confirmed"})
    assert response.status_code == 403
    assert response.get_json()["action"] == "request.confirm"


def test_status_endpoint_validates_input_and_authentication(app, login):
    anonymous = app.test_client()
    assert anonymous.patch("/api/requests/1001/status", json={"to_status": "in_progress"}).status_code == 401

    test_client = app.test_client()
    login(test_client, "petrov")
    assert test_client.patch("/api/requests/1001/status", json={}).status_code == 400
    assert test_client.patch("/api/requests/1001/status", json={"to_status": "неизвестный"}).status_code == 409
    assert test_client.patch("/api/requests/1001/status", data="not json", content_type="application/json").status_code == 400
    assert test_client.patch("/api/requests/999999/status", json={"to_status": "in_progress"}).status_code == 404
    assert by_id(test_client)[1001]["status"]["code"] == "created"

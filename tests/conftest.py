"""Общие фикстуры тестов: отдельная временная база данных для каждого теста."""

from __future__ import annotations

import pytest

from gorservice import create_app

DEMO_PASSWORD = "demo1234"


@pytest.fixture()
def app(tmp_path):
    application = create_app(
        {
            "TESTING": True,
            "DATABASE": str(tmp_path / "test.sqlite3"),
            "SECRET_KEY": "test-only-secret-key",
        }
    )
    yield application


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def login():
    def _login(test_client, username: str, password: str = DEMO_PASSWORD):
        response = test_client.post("/login", data={"login": username, "password": password})
        assert response.status_code == 302, f"Не удалось войти под {username}"
        return response

    return _login


@pytest.fixture()
def admin_client(app, login):
    test_client = app.test_client()
    login(test_client, "admin")
    return test_client


@pytest.fixture()
def find_user(admin_client):
    def _find(username: str) -> dict:
        response = admin_client.get("/api/admin/users")
        assert response.status_code == 200
        users = response.get_json()["users"]
        return next(user for user in users if user["login"] == username)

    return _find


@pytest.fixture()
def find_policy(admin_client):
    def _find(action: str, title_part: str) -> dict:
        response = admin_client.get("/api/admin/policies")
        assert response.status_code == 200
        policies = response.get_json()["policies"]
        return next(
            policy
            for policy in policies
            if policy["action"] == action and title_part.lower() in policy["title"].lower()
        )

    return _find


def visible_items(test_client) -> list[dict]:
    """Все заявки, которые API отдаёт текущему пользователю."""

    response = test_client.get("/api/requests")
    assert response.status_code == 200
    return response.get_json()["items"]


def by_id(test_client) -> dict[int, dict]:
    return {item["id"]: item for item in visible_items(test_client)}

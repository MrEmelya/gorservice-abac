"""Веб-страницы, вход и разграничение доступа к административным экранам."""

from __future__ import annotations

from conftest import DEMO_PASSWORD


def test_login_page_is_available_and_contains_demo_accounts(client):
    response = client.get("/login")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Вход в систему" in html
    assert "Демонстрационные аккаунты" in html
    assert 'data-demo-login="petrov"' in html
    assert 'data-demo-login="admin"' in html


def test_bad_password_is_rejected(client):
    response = client.post("/login", data={"login": "petrov", "password": "wrong-password"})
    assert response.status_code == 200
    assert "Неверный логин или пароль" in response.get_data(as_text=True)
    assert client.get("/api/requests").status_code == 401


def test_successful_login_and_logout(client):
    response = client.post("/login", data={"login": "petrov", "password": DEMO_PASSWORD})
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/requests")

    page = client.get("/requests")
    assert page.status_code == 200
    assert "Ваши атрибуты" in page.get_data(as_text=True)
    assert client.get("/api/requests").status_code == 200

    logout = client.post("/logout")
    assert logout.status_code == 302
    assert logout.headers["Location"].endswith("/login")
    assert client.get("/api/requests").status_code == 401
    assert client.get("/requests").status_code == 302


def test_anonymous_cannot_open_app_pages(client):
    for path in ("/", "/requests", "/admin/employees", "/admin/policies"):
        response = client.get(path)
        assert response.status_code == 302, path
        assert "/login" in response.headers["Location"], path
    api_response = client.get("/api/requests")
    assert api_response.status_code == 401
    assert api_response.is_json


def test_admin_lands_on_employees_and_can_open_admin_pages(app, login):
    admin = app.test_client()
    response = login(admin, "admin")
    assert response.headers["Location"].endswith("/admin/employees")

    employees = admin.get("/admin/employees")
    assert employees.status_code == 200
    assert "Сотрудники" in employees.get_data(as_text=True)
    assert "Изменить атрибуты сотрудника" in employees.get_data(as_text=True)

    policies = admin.get("/admin/policies")
    assert policies.status_code == 200
    html = policies.get_data(as_text=True)
    assert "Политики доступа" in html
    assert "Добавить политику" in html

    # У администратора нет доступа к заявкам, пока отдельное правило его не выдаст.
    requests_page = admin.get("/requests")
    assert requests_page.status_code == 200
    assert "Ваши атрибуты" in requests_page.get_data(as_text=True)


def test_regular_employee_gets_403_on_admin_pages(app, login):
    petrov = app.test_client()
    login(petrov, "petrov")

    employees = petrov.get("/admin/employees")
    assert employees.status_code == 403
    assert "Действие недоступно" in employees.get_data(as_text=True)
    policies = petrov.get("/admin/policies")
    assert policies.status_code == 403
    assert "admin.policies.manage" in policies.get_data(as_text=True)


def test_employee_navigation_has_no_admin_links(app, login):
    petrov = app.test_client()
    login(petrov, "petrov")
    html = petrov.get("/requests").get_data(as_text=True)
    assert 'href="/requests"' in html
    assert 'href="/admin/employees"' not in html
    assert 'href="/admin/policies"' not in html


def test_admin_navigation_reflects_permissions(app, login):
    admin = app.test_client()
    login(admin, "admin")
    html = admin.get("/admin/employees").get_data(as_text=True)
    assert 'href="/admin/employees"' in html
    assert 'href="/admin/policies"' in html
    assert 'href="/requests"' not in html
    assert "Алексей Воронов" in html

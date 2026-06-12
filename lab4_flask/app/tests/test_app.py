import re

import pytest

from app import create_app, reset_db, query_one


@pytest.fixture()
def app(tmp_path):
    test_app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret",
            "DATABASE": str(tmp_path / "test.sqlite"),
        }
    )
    with test_app.app_context():
        reset_db()
    yield test_app


@pytest.fixture()
def client(app):
    return app.test_client()


def login(client, login_value="user", password="qwerty", remember=False, follow_redirects=False, next_url=None):
    url = "/login/"
    if next_url:
        url += f"?next={next_url}"
    data = {"login": login_value, "password": password}
    if remember:
        data["remember"] = "on"
    return client.post(url, data=data, follow_redirects=follow_redirects)


def test_index_page_shows_users_and_view_links(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Список пользователей" in response.text
    assert "Иванов Иван Иванович" in response.text
    assert "Администратор" in response.text
    assert "Просмотр" in response.text


def test_anonymous_user_does_not_see_create_edit_delete_links(client):
    response = client.get("/")
    assert "Создание пользователя" not in response.text
    assert "Редактирование" not in response.text
    assert "Удаление" not in response.text
    assert "Изменить пароль" not in response.text


def test_authenticated_user_sees_create_edit_delete_links(client):
    login(client, follow_redirects=True)
    response = client.get("/")
    assert "Создание пользователя" in response.text
    assert "Редактирование" in response.text
    assert "Удаление" in response.text
    assert "Изменить пароль" in response.text


def test_user_view_is_available_for_anonymous_users(client):
    response = client.get("/users/1/")
    assert response.status_code == 200
    assert "Просмотр пользователя" in response.text
    assert "user" in response.text
    assert "Иванов" in response.text
    assert "Иван" in response.text
    assert "Администратор" in response.text


def test_user_view_returns_404_for_unknown_user(client):
    response = client.get("/users/999/")
    assert response.status_code == 404


def test_login_success_redirects_to_index_and_shows_flash(client):
    response = login(client, follow_redirects=True)
    assert response.status_code == 200
    assert "Вы успешно вошли." in response.text
    assert "Список пользователей" in response.text


def test_login_failure_stays_on_login_page_and_shows_error(client):
    response = login(client, password="wrong", follow_redirects=True)
    assert response.status_code == 200
    assert "Вход" in response.text
    assert "Неверный логин или пароль." in response.text


def test_remember_me_sets_remember_token_cookie(client):
    response = login(client, remember=True)
    cookies = response.headers.getlist("Set-Cookie")
    remember_cookies = [cookie for cookie in cookies if cookie.startswith("remember_token=")]
    assert remember_cookies
    assert "Expires=" in remember_cookies[0]


def test_create_page_requires_authentication(client):
    response = client.get("/users/create/", follow_redirects=True)
    assert response.status_code == 200
    assert "Для доступа к запрашиваемой странице необходимо пройти процедуру аутентификации." in response.text
    assert "Вход" in response.text


def test_create_valid_user_adds_record_and_redirects(client):
    login(client)
    response = client.post(
        "/users/create/",
        data={
            "login": "newuser1",
            "password": "Strong123",
            "last_name": "Сидоров",
            "first_name": "Сидор",
            "middle_name": "Сидорович",
            "role_id": "2",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "Пользователь успешно создан." in response.text
    assert "Сидоров Сидор Сидорович" in response.text


def test_create_user_with_empty_required_fields_shows_validation_errors(client):
    login(client)
    response = client.post(
        "/users/create/",
        data={"login": "", "password": "", "last_name": "", "first_name": "", "middle_name": "", "role_id": ""},
    )
    assert response.status_code == 200
    assert "is-invalid" in response.text
    assert response.text.count("Поле не может быть пустым.") >= 4


def test_create_user_with_invalid_login_shows_error(client):
    login(client)
    response = client.post(
        "/users/create/",
        data={
            "login": "иван!",
            "password": "Strong123",
            "last_name": "Иванов",
            "first_name": "Иван",
            "middle_name": "",
            "role_id": "",
        },
    )
    assert "Логин должен состоять только из латинских букв и цифр." in response.text
    assert "is-invalid" in response.text


def test_create_user_with_short_login_shows_error(client):
    login(client)
    response = client.post(
        "/users/create/",
        data={
            "login": "abc",
            "password": "Strong123",
            "last_name": "Иванов",
            "first_name": "Иван",
            "middle_name": "",
            "role_id": "",
        },
    )
    assert "Логин должен содержать не менее 5 символов." in response.text


def test_create_user_with_invalid_password_shows_error(client):
    login(client)
    response = client.post(
        "/users/create/",
        data={
            "login": "validlogin",
            "password": "weak",
            "last_name": "Иванов",
            "first_name": "Иван",
            "middle_name": "",
            "role_id": "",
        },
    )
    assert "Пароль должен содержать не менее 8 символов." in response.text
    assert "is-invalid" in response.text


def test_duplicate_login_shows_database_error_message(client):
    login(client)
    response = client.post(
        "/users/create/",
        data={
            "login": "student",
            "password": "Strong123",
            "last_name": "Иванов",
            "first_name": "Иван",
            "middle_name": "",
            "role_id": "1",
        },
    )
    assert "Пользователь с таким логином уже существует." in response.text
    assert "При создании пользователя возникла ошибка." in response.text


def test_edit_page_requires_authentication(client):
    response = client.get("/users/1/edit/", follow_redirects=True)
    assert "Для доступа к запрашиваемой странице необходимо пройти процедуру аутентификации." in response.text
    assert "Вход" in response.text


def test_edit_form_has_no_login_and_password_inputs(client):
    login(client)
    response = client.get("/users/1/edit/")
    assert response.status_code == 200
    assert "Редактирование пользователя" in response.text
    assert 'name="login"' not in response.text
    assert 'name="password"' not in response.text
    assert "Иванов" in response.text


def test_edit_user_updates_data(client):
    login(client)
    response = client.post(
        "/users/1/edit/",
        data={
            "last_name": "Смирнов",
            "first_name": "Артём",
            "middle_name": "Петрович",
            "role_id": "3",
        },
        follow_redirects=True,
    )
    assert "Данные пользователя успешно обновлены." in response.text
    assert "Смирнов Артём Петрович" in response.text
    assert "Гость" in response.text


def test_edit_user_validation_errors(client):
    login(client)
    response = client.post("/users/1/edit/", data={"last_name": "", "first_name": "", "middle_name": "", "role_id": ""})
    assert "is-invalid" in response.text
    assert response.text.count("Поле не может быть пустым.") >= 2


def test_delete_button_modal_is_present_for_authenticated_users(client):
    login(client)
    response = client.get("/")
    assert "Вы уверены, что хотите удалить пользователя Иванов Иван Иванович?" in response.text
    assert "Да" in response.text
    assert "Нет" in response.text


def test_delete_requires_post_and_authentication(client):
    response = client.post("/users/2/delete/", follow_redirects=True)
    assert "Для доступа к запрашиваемой странице необходимо пройти процедуру аутентификации." in response.text


def test_delete_user_removes_record(client):
    login(client)
    response = client.post("/users/2/delete/", follow_redirects=True)
    assert response.status_code == 200
    assert "успешно удалён" in response.text
    with client.application.app_context():
        assert query_one("SELECT * FROM users WHERE id = ?", (2,)) is None


def test_change_password_requires_authentication(client):
    response = client.get("/change-password/", follow_redirects=True)
    assert "Для доступа к запрашиваемой странице необходимо пройти процедуру аутентификации." in response.text
    assert "Вход" in response.text


def test_change_password_with_wrong_old_password_shows_error(client):
    login(client)
    response = client.post(
        "/change-password/",
        data={"old_password": "bad", "new_password": "NewStrong123", "confirm_password": "NewStrong123"},
    )
    assert "Старый пароль введён неверно." in response.text
    assert "is-invalid" in response.text


def test_change_password_with_mismatch_shows_error(client):
    login(client)
    response = client.post(
        "/change-password/",
        data={"old_password": "qwerty", "new_password": "NewStrong123", "confirm_password": "OtherStrong123"},
    )
    assert "Новые пароли не совпадают." in response.text
    assert "is-invalid" in response.text


def test_change_password_success_changes_password(client):
    login(client)
    response = client.post(
        "/change-password/",
        data={"old_password": "qwerty", "new_password": "NewStrong123", "confirm_password": "NewStrong123"},
        follow_redirects=True,
    )
    assert "Пароль успешно изменён." in response.text

    client.get("/logout/", follow_redirects=True)
    response = login(client, password="NewStrong123", follow_redirects=True)
    assert "Вы успешно вошли." in response.text


def test_user_without_role_is_displayed_as_no_role(client):
    response = client.get("/")
    assert "Алексей" in response.text
    assert "Без роли" in response.text

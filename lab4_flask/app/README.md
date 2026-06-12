# Лабораторная работа 4 — Flask CRUD пользователей

## Функциональность

- авторизация через Flask-Login;
- загрузка пользователя для входа из SQLite-БД;
- список пользователей на главной странице;
- просмотр пользователя;
- создание пользователя;
- редактирование пользователя;
- удаление пользователя через модальное окно Bootstrap;
- серверная валидация логина, пароля, фамилии и имени;
- смена пароля текущего пользователя;
- тесты для реализованного функционала.

## Тестовый пользователь

- логин: `user`
- пароль: `qwerty`

## Локальный запуск

```bash
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python -m pytest tests/
python app.py
```

Сайт будет доступен по адресу:

```text
http://127.0.0.1:5000/
```

## Структура

```text
app.py
requirements.txt
Procfile
amvera.yml
pythonanywhere_wsgi_example.py
templates/
static/
tests/
```

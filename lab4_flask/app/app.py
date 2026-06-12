import os
import re
import sqlite3
from datetime import timedelta
from functools import wraps

from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import (
    LoginManager,
    UserMixin,
    current_user,
    login_required,
    login_user,
    logout_user,
)
from werkzeug.security import check_password_hash, generate_password_hash


login_manager = LoginManager()


class AuthUser(UserMixin):
    def __init__(self, user_id, login, password_hash, last_name=None, first_name=None, middle_name=None, role_id=None):
        self.id = str(user_id)
        self.login = login
        self.password_hash = password_hash
        self.last_name = last_name
        self.first_name = first_name
        self.middle_name = middle_name
        self.role_id = role_id

    @property
    def full_name(self):
        return make_full_name(self.last_name, self.first_name, self.middle_name)


def make_full_name(last_name, first_name, middle_name=None):
    parts = [last_name, first_name, middle_name]
    return " ".join(part for part in parts if part).strip() or "—"


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY="dev-secret-key-change-me",
        DATABASE=os.path.join(app.instance_path, "app.sqlite"),
        REMEMBER_COOKIE_DURATION=timedelta(days=14),
    )

    if test_config:
        app.config.update(test_config)

    os.makedirs(app.instance_path, exist_ok=True)

    login_manager.init_app(app)
    login_manager.login_view = "login"
    login_manager.login_message = "Для доступа к запрашиваемой странице необходимо пройти процедуру аутентификации."
    login_manager.login_message_category = "warning"

    @login_manager.user_loader
    def load_user(user_id):
        row = get_user_by_id(user_id)
        if row is None:
            return None
        return AuthUser(
            row["id"],
            row["login"],
            row["password_hash"],
            row["last_name"],
            row["first_name"],
            row["middle_name"],
            row["role_id"],
        )

    @app.before_request
    def ensure_db():
        init_db()

    @app.teardown_appcontext
    def close_db(error=None):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    @app.context_processor
    def inject_helpers():
        return {"make_full_name": make_full_name}

    @app.route("/")
    def index():
        users = query_all(
            """
            SELECT users.id, users.login, users.last_name, users.first_name, users.middle_name,
                   users.created_at, roles.name AS role_name
            FROM users
            LEFT JOIN roles ON roles.id = users.role_id
            ORDER BY users.id
            """
        )
        return render_template("index.html", users=users)

    @app.route("/login/", methods=["GET", "POST"])
    def login():
        if current_user.is_authenticated:
            return redirect(url_for("index"))

        if request.method == "POST":
            login_value = request.form.get("login", "")
            password = request.form.get("password", "")
            remember = bool(request.form.get("remember"))
            row = query_one("SELECT * FROM users WHERE login = ?", (login_value,))

            if row is not None and check_password_hash(row["password_hash"], password):
                user = AuthUser(
                    row["id"],
                    row["login"],
                    row["password_hash"],
                    row["last_name"],
                    row["first_name"],
                    row["middle_name"],
                    row["role_id"],
                )
                login_user(user, remember=remember)
                flash("Вы успешно вошли.", "success")
                next_url = request.args.get("next")
                if next_url and next_url.startswith("/") and not next_url.startswith("//"):
                    return redirect(next_url)
                return redirect(url_for("index"))

            flash("Неверный логин или пароль.", "danger")

        return render_template("login.html")

    @app.route("/logout/")
    @login_required
    def logout():
        logout_user()
        flash("Вы вышли из системы.", "info")
        return redirect(url_for("index"))

    @app.route("/users/<int:user_id>/")
    def user_view(user_id):
        user = get_user_with_role_or_404(user_id)
        return render_template("user_view.html", user=user)

    @app.route("/users/create/", methods=["GET", "POST"])
    @login_required
    def user_create():
        roles = get_roles()
        form = form_to_dict()
        errors = {}

        if request.method == "POST":
            errors = validate_user_form(form, require_login_password=True)
            if not errors:
                try:
                    db = get_db()
                    db.execute(
                        """
                        INSERT INTO users (login, password_hash, last_name, first_name, middle_name, role_id)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            form["login"].strip(),
                            generate_password_hash(form["password"]),
                            form["last_name"].strip(),
                            form["first_name"].strip(),
                            normalize_optional(form.get("middle_name")),
                            normalize_role_id(form.get("role_id")),
                        ),
                    )
                    db.commit()
                    flash("Пользователь успешно создан.", "success")
                    return redirect(url_for("index"))
                except sqlite3.IntegrityError:
                    errors["login"] = "Пользователь с таким логином уже существует."
                    flash("При создании пользователя возникла ошибка.", "danger")

        return render_template(
            "user_create.html",
            form=form,
            roles=roles,
            errors=errors,
            show_login_password=True,
        )

    @app.route("/users/<int:user_id>/edit/", methods=["GET", "POST"])
    @login_required
    def user_edit(user_id):
        user = get_user_with_role_or_404(user_id)
        roles = get_roles()
        errors = {}

        if request.method == "POST":
            form = form_to_dict()
            errors = validate_user_form(form, require_login_password=False)
            if not errors:
                try:
                    db = get_db()
                    db.execute(
                        """
                        UPDATE users
                        SET last_name = ?, first_name = ?, middle_name = ?, role_id = ?
                        WHERE id = ?
                        """,
                        (
                            form["last_name"].strip(),
                            form["first_name"].strip(),
                            normalize_optional(form.get("middle_name")),
                            normalize_role_id(form.get("role_id")),
                            user_id,
                        ),
                    )
                    db.commit()
                    flash("Данные пользователя успешно обновлены.", "success")
                    return redirect(url_for("index"))
                except sqlite3.DatabaseError:
                    flash("При обновлении пользователя возникла ошибка.", "danger")
        else:
            form = {
                "last_name": user["last_name"] or "",
                "first_name": user["first_name"] or "",
                "middle_name": user["middle_name"] or "",
                "role_id": "" if user["role_id"] is None else str(user["role_id"]),
            }

        return render_template(
            "user_edit.html",
            user=user,
            form=form,
            roles=roles,
            errors=errors,
            show_login_password=False,
        )

    @app.route("/users/<int:user_id>/delete/", methods=["POST"])
    @login_required
    def user_delete(user_id):
        user = get_user_with_role_or_404(user_id)
        try:
            db = get_db()
            db.execute("DELETE FROM users WHERE id = ?", (user_id,))
            db.commit()
            flash(f"Пользователь {make_full_name(user['last_name'], user['first_name'], user['middle_name'])} успешно удалён.", "success")
        except sqlite3.DatabaseError:
            flash("При удалении пользователя возникла ошибка.", "danger")
        return redirect(url_for("index"))

    @app.route("/change-password/", methods=["GET", "POST"])
    @login_required
    def change_password():
        errors = {}
        form = {
            "old_password": "",
            "new_password": "",
            "confirm_password": "",
        }

        if request.method == "POST":
            form = {
                "old_password": request.form.get("old_password", ""),
                "new_password": request.form.get("new_password", ""),
                "confirm_password": request.form.get("confirm_password", ""),
            }
            current_row = get_user_by_id(current_user.id)

            if not current_row or not check_password_hash(current_row["password_hash"], form["old_password"]):
                errors["old_password"] = "Старый пароль введён неверно."

            new_password_error = validate_password(form["new_password"])
            if new_password_error:
                errors["new_password"] = new_password_error

            if form["new_password"] != form["confirm_password"]:
                errors["confirm_password"] = "Новые пароли не совпадают."

            if errors:
                flash("Проверьте корректность заполнения формы.", "danger")
            else:
                db = get_db()
                db.execute(
                    "UPDATE users SET password_hash = ? WHERE id = ?",
                    (generate_password_hash(form["new_password"]), current_user.id),
                )
                db.commit()
                flash("Пароль успешно изменён.", "success")
                return redirect(url_for("index"))

        return render_template("change_password.html", form=form, errors=errors)

    return app


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app_config_database())
        g.db.row_factory = sqlite3.Row
    return g.db


def current_app_config_database():
    from flask import current_app

    return current_app.config["DATABASE"]


def init_db():
    db = get_db()
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS roles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            description TEXT
        );

        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            login TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            last_name TEXT,
            first_name TEXT NOT NULL,
            middle_name TEXT,
            role_id INTEGER,
            created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (role_id) REFERENCES roles(id) ON DELETE SET NULL
        );
        """
    )
    seed_default_data(db)
    db.commit()


def reset_db():
    db = get_db()
    db.executescript(
        """
        DROP TABLE IF EXISTS users;
        DROP TABLE IF EXISTS roles;
        """
    )
    db.commit()
    init_db()


def seed_default_data(db):
    role_count = db.execute("SELECT COUNT(*) AS count FROM roles").fetchone()["count"]
    if role_count == 0:
        db.executemany(
            "INSERT INTO roles (name, description) VALUES (?, ?)",
            [
                ("Администратор", "Пользователь с расширенными правами"),
                ("Пользователь", "Обычный пользователь системы"),
                ("Гость", "Пользователь с ограниченными правами"),
            ],
        )

    user_count = db.execute("SELECT COUNT(*) AS count FROM users").fetchone()["count"]
    if user_count == 0:
        admin_role = db.execute("SELECT id FROM roles WHERE name = ?", ("Администратор",)).fetchone()["id"]
        user_role = db.execute("SELECT id FROM roles WHERE name = ?", ("Пользователь",)).fetchone()["id"]
        db.executemany(
            """
            INSERT INTO users (login, password_hash, last_name, first_name, middle_name, role_id)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                ("user", generate_password_hash("qwerty"), "Иванов", "Иван", "Иванович", admin_role),
                ("student", generate_password_hash("Student123"), "Петров", "Пётр", None, user_role),
                ("norole", generate_password_hash("NoRole123"), None, "Алексей", None, None),
            ],
        )


def query_one(sql, params=()):
    return get_db().execute(sql, params).fetchone()


def query_all(sql, params=()):
    return get_db().execute(sql, params).fetchall()


def get_user_by_id(user_id):
    return query_one("SELECT * FROM users WHERE id = ?", (user_id,))


def get_user_with_role_or_404(user_id):
    user = query_one(
        """
        SELECT users.*, roles.name AS role_name
        FROM users
        LEFT JOIN roles ON roles.id = users.role_id
        WHERE users.id = ?
        """,
        (user_id,),
    )
    if user is None:
        abort(404)
    return user


def get_roles():
    return query_all("SELECT id, name, description FROM roles ORDER BY id")


def form_to_dict():
    return {
        "login": request.form.get("login", ""),
        "password": request.form.get("password", ""),
        "last_name": request.form.get("last_name", ""),
        "first_name": request.form.get("first_name", ""),
        "middle_name": request.form.get("middle_name", ""),
        "role_id": request.form.get("role_id", ""),
    }


def normalize_optional(value):
    if value is None:
        return None
    value = value.strip()
    return value or None


def normalize_role_id(value):
    if value is None or value == "":
        return None
    return int(value)


def validate_user_form(form, require_login_password):
    errors = {}

    if require_login_password:
        login_error = validate_login(form.get("login", ""))
        if login_error:
            errors["login"] = login_error

        password_error = validate_password(form.get("password", ""))
        if password_error:
            errors["password"] = password_error

    if not form.get("last_name", "").strip():
        errors["last_name"] = "Поле не может быть пустым."

    if not form.get("first_name", "").strip():
        errors["first_name"] = "Поле не может быть пустым."

    return errors


def validate_login(login):
    if not login.strip():
        return "Поле не может быть пустым."
    if len(login) < 5:
        return "Логин должен содержать не менее 5 символов."
    if not re.fullmatch(r"[A-Za-z0-9]+", login):
        return "Логин должен состоять только из латинских букв и цифр."
    return None


PASSWORD_ALLOWED_RE = re.compile(r"^[A-Za-zА-Яа-яЁё0-9~!?@#$%^&*_\-+()\[\]{}></\\|\"'.,:;]+$")


def validate_password(password):
    if not password:
        return "Поле не может быть пустым."
    if len(password) < 8:
        return "Пароль должен содержать не менее 8 символов."
    if len(password) > 128:
        return "Пароль должен содержать не более 128 символов."
    if any(ch.isspace() for ch in password):
        return "Пароль не должен содержать пробелов."
    if not PASSWORD_ALLOWED_RE.fullmatch(password):
        return "Пароль содержит недопустимые символы."
    if not any(ch.isupper() for ch in password):
        return "Пароль должен содержать как минимум одну заглавную букву."
    if not any(ch.islower() for ch in password):
        return "Пароль должен содержать как минимум одну строчную букву."
    if not re.search(r"[0-9]", password):
        return "Пароль должен содержать как минимум одну цифру."
    return None


app = create_app()


if __name__ == "__main__":
    app.run(debug=True)

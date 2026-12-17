"""ГородСервис — учебное веб-приложение с атрибутной моделью доступа (ABAC)."""

from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

import click
from flask import Flask, request

from . import db

__version__ = "1.0.0"


def create_app(test_config: dict | None = None) -> Flask:
    """Создать приложение. test_config используется в автоматических тестах."""

    app = Flask(__name__, instance_relative_config=True)
    default_database = os.environ.get("GORSERVICE_DB") or str(Path(app.instance_path) / "gorservice.sqlite3")
    app.config.from_mapping(
        DATABASE=default_database,
        SECRET_KEY=os.environ.get("SECRET_KEY", "gorservice-educational-development-key-change-me"),
        PERMANENT_SESSION_LIFETIME=timedelta(days=7),
        SESSION_COOKIE_NAME="gorservice_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        MAX_CONTENT_LENGTH=64 * 1024,
    )
    if test_config:
        app.config.update(test_config)

    app.json.ensure_ascii = False
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    if app.config["DATABASE"] != ":memory:":
        Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)

    # Создаёт таблицы и заполняет их, только если база ещё пустая.
    db.init_database(app.config["DATABASE"])
    db.init_app(app)

    from .web import bp as web_bp

    app.register_blueprint(web_bp)

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.cli.command("reset-db")
    @click.option("--yes", is_flag=True, help="Не спрашивать подтверждение.")
    def reset_db_command(yes: bool) -> None:
        """Пересоздать базу с демонстрационными данными."""

        if not yes and not click.confirm("Удалить текущие данные и вернуть демонстрационные?"):
            click.echo("Отменено.")
            return
        db.reset_database(app.config["DATABASE"])
        click.echo(f"База пересоздана: {app.config['DATABASE']}")

    return app

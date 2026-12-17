"""Подключение к SQLite и первичная инициализация базы."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

from flask import current_app, g

from .seed import seed_database

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def connect_database(path: str) -> sqlite3.Connection:
    """Открыть соединение с включёнными внешними ключами.

    isolation_level=None включает режим autocommit; там, где нужна
    атомарная операция, транзакция открывается явно через BEGIN IMMEDIATE.
    """

    conn = sqlite3.connect(path, timeout=5.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def init_database(path: str, now: datetime | None = None) -> None:
    """Создать схему и заполнить пустую базу демонстрационными данными."""

    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = connect_database(path)
    try:
        if path != ":memory:":
            conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        role_count = conn.execute("SELECT COUNT(*) FROM roles").fetchone()[0]
        if role_count == 0:
            conn.execute("BEGIN IMMEDIATE")
            try:
                seed_database(conn, now=now)
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
    finally:
        conn.close()


def reset_database(path: str, now: datetime | None = None) -> None:
    """Удалить файл базы вместе с WAL-журналом и создать базу заново."""

    if path == ":memory:":
        raise ValueError("Нельзя сбросить базу в памяти.")
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(path + suffix)
        if candidate.exists():
            candidate.unlink()
    init_database(path, now=now)


def get_db() -> sqlite3.Connection:
    """Соединение, привязанное к текущему запросу Flask."""

    if "db" not in g:
        g.db = connect_database(current_app.config["DATABASE"])
    return g.db


def close_db(_exception=None) -> None:
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_app(app) -> None:
    app.teardown_appcontext(close_db)

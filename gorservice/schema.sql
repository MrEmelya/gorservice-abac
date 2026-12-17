-- Схема данных учебного приложения «ГородСервис».
-- Права доступа не хранятся в коде: они описываются строками таблицы policies.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS roles (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    code        TEXT NOT NULL UNIQUE,
    name        TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS departments (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS districts (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS work_types (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    code          TEXT NOT NULL UNIQUE,
    name          TEXT NOT NULL UNIQUE,
    department_id INTEGER NOT NULL REFERENCES departments(id)
);

CREATE TABLE IF NOT EXISTS statuses (
    code       TEXT PRIMARY KEY,
    label      TEXT NOT NULL,
    tone       TEXT NOT NULL,
    sort_order INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    login         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    full_name     TEXT NOT NULL,
    position      TEXT NOT NULL DEFAULT '',
    role_id       INTEGER NOT NULL REFERENCES roles(id),
    department_id INTEGER REFERENCES departments(id),
    district_id   INTEGER REFERENCES districts(id),
    is_active     INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS requests (
    id           INTEGER PRIMARY KEY,
    title        TEXT NOT NULL,
    description  TEXT NOT NULL,
    address      TEXT NOT NULL,
    priority     TEXT NOT NULL DEFAULT 'normal'
                 CHECK (priority IN ('low', 'normal', 'high')),
    work_type_id INTEGER NOT NULL REFERENCES work_types(id),
    district_id  INTEGER NOT NULL REFERENCES districts(id),
    status       TEXT NOT NULL REFERENCES statuses(code),
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS request_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id  INTEGER NOT NULL REFERENCES requests(id) ON DELETE CASCADE,
    from_status TEXT NOT NULL REFERENCES statuses(code),
    to_status   TEXT NOT NULL REFERENCES statuses(code),
    actor_id    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at  TEXT NOT NULL
);

-- Маршрут согласования. Каждый переход ссылается на действие, которое
-- проверяется движком ABAC. Сам по себе маршрут никому не выдаёт прав.
CREATE TABLE IF NOT EXISTS workflow_transitions (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    from_status      TEXT NOT NULL REFERENCES statuses(code),
    to_status        TEXT NOT NULL REFERENCES statuses(code),
    permission_action TEXT NOT NULL,
    label            TEXT NOT NULL,
    button_tone      TEXT NOT NULL DEFAULT 'primary',
    sort_order       INTEGER NOT NULL DEFAULT 0,
    UNIQUE (from_status, to_status)
);

-- Справочник действий для интерфейса. Права на действия задаются политиками.
CREATE TABLE IF NOT EXISTS actions (
    code        TEXT PRIMARY KEY,
    label       TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    group_label TEXT NOT NULL DEFAULT '',
    sort_order  INTEGER NOT NULL DEFAULT 0
);

-- Политика — атомарное правило «эффект + действие + условия».
-- conditions: JSON-объект с секциями subject / resource / environment.
-- Отсутствующее условие означает «любое значение» (аналог *).
CREATE TABLE IF NOT EXISTS policies (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    effect      TEXT NOT NULL DEFAULT 'allow' CHECK (effect IN ('allow', 'deny')),
    action      TEXT NOT NULL,
    conditions  TEXT NOT NULL DEFAULT '{}',
    enabled     INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_users_role ON users(role_id);
CREATE INDEX IF NOT EXISTS idx_requests_status ON requests(status);
CREATE INDEX IF NOT EXISTS idx_requests_district ON requests(district_id);
CREATE INDEX IF NOT EXISTS idx_requests_work_type ON requests(work_type_id);
CREATE INDEX IF NOT EXISTS idx_events_request ON request_events(request_id);
CREATE INDEX IF NOT EXISTS idx_policies_action ON policies(action);

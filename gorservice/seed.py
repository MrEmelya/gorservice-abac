"""Демонстрационные данные и стартовый набор политик.

Здесь названия ролей встречаются только как данные для первичного заполнения
базы. После запуска права определяются исключительно строками таблицы policies:
администратор может менять их через интерфейс, не трогая Python-код.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from functools import lru_cache

from werkzeug.security import generate_password_hash

from .abac import conditions_to_json

DEMO_PASSWORD = "demo1234"

ROLES = [
    ("admin", "Администратор", "Настраивает сотрудников и политики доступа. Доступ к заявкам появляется только после выдачи политикой."),
    ("head", "Руководитель отдела", "Отвечает за направление работ и видит заявки своего подразделения по всему городу."),
    ("executor", "Исполнитель", "Работает с заявками своего подразделения в закреплённом районе."),
    ("inspector", "Проверяющий", "Проверяет выполненные работы в закреплённом районе независимо от вида работ."),
]

DEPARTMENTS = [
    "Дорожная служба",
    "Служба освещения",
    "Служба озеленения",
]

DISTRICTS = [
    "Центральный",
    "Северный",
    "Южный",
    "Западный",
]

WORK_TYPES = [
    ("roads", "Ремонт дорожного покрытия", 1),
    ("lighting", "Ремонт уличного освещения", 2),
    ("greenery", "Уход за зелёными насаждениями", 3),
]

STATUSES = [
    ("created", "Создана", "new", 1),
    ("in_progress", "В работе", "work", 2),
    ("completed", "Выполнена", "done", 3),
    ("confirmed", "Подтверждена", "ok", 4),
]

ACTIONS = [
    ("request.view", "Просмотр заявок", "Видеть заявку в списке и открывать её карточку.", "Заявки", 1),
    ("request.change_status", "Смена статуса", "Переводить заявку по маршруту «Создана → В работе → Выполнена».", "Заявки", 2),
    ("request.confirm", "Подтверждение заявки", "Подтверждать выполненные работы.", "Заявки", 3),
    ("admin.users.manage", "Управление сотрудниками", "Видеть сотрудников и менять их роли, подразделения и районы.", "Администрирование", 4),
    ("admin.policies.manage", "Управление политиками", "Просматривать, создавать, изменять и удалять правила доступа.", "Администрирование", 5),
]

# id, from_status, to_status, permission_action, кнопка, стиль, порядок
TRANSITIONS = [
    (1, "created", "in_progress", "request.change_status", "Взять в работу", "primary", 1),
    (2, "in_progress", "completed", "request.change_status", "Завершить", "finish", 2),
    (3, "completed", "confirmed", "request.confirm", "Подтвердить", "confirm", 3),
]

# (login, ФИО, должность, код роли, id подразделения, id района)
USERS = [
    ("admin", "Алексей Воронов", "Системный администратор", "admin", None, None),
    ("orlov", "Виктор Орлов", "Начальник дорожной службы", "head", 1, None),
    ("sokolova", "Елена Соколова", "Начальник службы освещения", "head", 2, None),
    ("belova", "Марина Белова", "Начальник службы озеленения", "head", 3, None),
    ("petrov", "Иван Петров", "Мастер дорожных работ", "executor", 1, 1),
    ("smirnov", "Алексей Смирнов", "Мастер дорожных работ", "executor", 1, 2),
    ("kuznetsova", "Ольга Кузнецова", "Электромонтёр", "executor", 2, 1),
    ("volkov", "Дмитрий Волков", "Мастер по озеленению", "executor", 3, 3),
    ("morozova", "Анна Морозова", "Инспектор по благоустройству", "inspector", None, 1),
    ("lebedev", "Павел Лебедев", "Инспектор по благоустройству", "inspector", None, 3),
    ("novikova", "Екатерина Новикова", "Инспектор по благоустройству", "inspector", None, 2),
]

# Стартовые правила. Это обычные строки БД: их можно менять через веб-интерфейс.
# Отсутствие секции resource (например, у администратора) = любой ресурс.
POLICIES = [
    {
        "title": "Руководитель видит заявки своего отдела",
        "description": "Все заявки по виду работ подразделения сотрудника — в любом районе и с любым статусом.",
        "effect": "allow",
        "action": "request.view",
        "conditions": {
            "subject": {"role_code": {"eq": "head"}},
            "resource": {"department_id": {"eq_subject": "department_id"}},
        },
    },
    {
        "title": "Исполнитель видит заявки своего отдела и района",
        "description": "Только пересечение подразделения сотрудника и закреплённого за ним района; статус не ограничен.",
        "effect": "allow",
        "action": "request.view",
        "conditions": {
            "subject": {"role_code": {"eq": "executor"}},
            "resource": {
                "department_id": {"eq_subject": "department_id"},
                "district_id": {"eq_subject": "district_id"},
            },
        },
    },
    {
        "title": "Исполнитель меняет статус доступных заявок",
        "description": "Разрешено переводить в работу и завершать заявки своего подразделения и района. Выполненные и подтверждённые заявки уже не меняются.",
        "effect": "allow",
        "action": "request.change_status",
        "conditions": {
            "subject": {"role_code": {"eq": "executor"}},
            "resource": {
                "department_id": {"eq_subject": "department_id"},
                "district_id": {"eq_subject": "district_id"},
                "status": {"in": ["created", "in_progress"]},
            },
        },
    },
    {
        "title": "Проверяющий видит выполненные заявки своего района",
        "description": "Любые виды работ в закреплённом районе, но только в статусе «Выполнена».",
        "effect": "allow",
        "action": "request.view",
        "conditions": {
            "subject": {"role_code": {"eq": "inspector"}},
            "resource": {
                "district_id": {"eq_subject": "district_id"},
                "status": {"in": ["completed"]},
            },
        },
    },
    {
        "title": "Проверяющий подтверждает выполненные заявки",
        "description": "Подтвердить можно только выполненную заявку в закреплённом районе; вид работ значения не имеет.",
        "effect": "allow",
        "action": "request.confirm",
        "conditions": {
            "subject": {"role_code": {"eq": "inspector"}},
            "resource": {
                "district_id": {"eq_subject": "district_id"},
                "status": {"eq": "completed"},
            },
        },
    },
    {
        "title": "Администратор управляет сотрудниками",
        "description": "Доступ к списку сотрудников и изменению их роли, подразделения и района.",
        "effect": "allow",
        "action": "admin.users.manage",
        "conditions": {"subject": {"role_code": {"eq": "admin"}}},
    },
    {
        "title": "Администратор управляет политиками",
        "description": "Доступ к просмотру, созданию, изменению, включению и удалению правил доступа.",
        "effect": "allow",
        "action": "admin.policies.manage",
        "conditions": {"subject": {"role_code": {"eq": "admin"}}},
    },
]


def _request(
    id_: int,
    title: str,
    description: str,
    address: str,
    priority: str,
    work_type_id: int,
    district_id: int,
    status: str,
    hours_ago: int,
) -> dict:
    return {
        "id": id_,
        "title": title,
        "description": description,
        "address": address,
        "priority": priority,
        "work_type_id": work_type_id,
        "district_id": district_id,
        "status": status,
        "hours_ago": hours_ago,
    }


# 23 заявки: три вида работ, четыре района, четыре статуса.
REQUESTS = [
    # Дорожная служба
    _request(1001, "Глубокая яма на проезжей части",
             "На пересечении улиц после таяния снега образовалась яма шириной около метра. Мешает движению транспорта, особенно в тёмное время суток.",
             "ул. Ленина, 14", "high", 1, 1, "created", 2),
    _request(1002, "Провисание люка у пешеходного перехода",
             "Крышка люка просела ниже уровня асфальта. Пешеходы и автомобилисты вынуждены объезжать препятствие.",
             "пр-т Строителей, 27", "normal", 1, 1, "in_progress", 9),
    _request(1003, "Разрушен бордюрный камень на остановке",
             "На остановке общественного транспорта выкрошились три секции бордюра. Требуется замена и восстановление примыкания.",
             "ул. Гагарина, 8", "normal", 1, 1, "completed", 26),
    _request(1004, "Выбоина во дворовом проезде",
             "Во дворе дома образовалась выбоина размером примерно 60 на 80 сантиметров. После дождя в ней скапливается вода.",
             "ул. Полярная, 3", "normal", 1, 2, "created", 5),
    _request(1005, "Проседание асфальта после ремонта теплосети",
             "На участке длиной около четырёх метров просело дорожное полотно. Есть риск повреждения колёс и повреждения коммуникаций.",
             "ул. Снежная, 19", "high", 1, 2, "in_progress", 15),
    _request(1006, "Аварийный участок дороги у школы",
             "На подъезде к школе образовалась сеть трещин с разрушением покрытия. Работы выполнены и ожидают проверки.",
             "ул. Школьная, 42", "high", 1, 3, "confirmed", 72),
    _request(1007, "Скол асфальта на съезде с моста",
             "На съезде с моста повреждён край дорожного покрытия. Движение не перекрыто, требуется локальный ремонт карты.",
             "Заречная наб., 5", "low", 1, 4, "completed", 48),
    # Служба освещения
    _request(1011, "Не горит группа фонарей на бульваре",
             "Три светильника подряд не работают на участке от остановки до перекрёстка. Вечером пешеходная зона остаётся без освещения.",
             "ул. Солнечная, 12", "high", 2, 1, "completed", 20),
    _request(1012, "Мигает уличный светильник",
             "Светильник у второго подъезда периодически мигает и гаснет. Вероятно, повреждён драйвер или контакт в опоре.",
             "ул. Садовая, 7", "normal", 2, 1, "created", 3),
    _request(1013, "Повреждена опора освещения",
             "После ДТП опора наклонилась, открыт электрический отсек. Необходимо оградить место и восстановить крепление.",
             "ул. Речная, 18", "high", 2, 1, "in_progress", 11),
    _request(1014, "Не работает освещение во дворе",
             "Не светят два дворовых фонаря возле детской площадки. Жители просят проверить линию и заменить лампы.",
             "ул. Полярная, 11", "low", 2, 2, "created", 6),
    _request(1015, "Погас прожектор на детской площадке",
             "Прожектор над игровой зоной не включается. Работы завершены, нужно проверить результат на месте.",
             "ул. Южная, 4", "normal", 2, 3, "completed", 30),
    _request(1016, "Требуется замена лампы в переходе",
             "В подземном переходе не горит один из светильников. Освещения недостаточно для безопасного спуска по лестнице.",
             "ул. Западная, 22", "normal", 2, 4, "in_progress", 13),
    _request(1017, "Повреждение кабеля уличного освещения",
             "При земляных работах повреждена кабельная линия. Питание восстановлено, участок ожидает приёмки.",
             "ул. Луговая, 9", "low", 2, 4, "confirmed", 60),
    _request(1018, "Не работают светильники на пешеходной дорожке",
             "На дорожке вдоль сквера не включаются два светильника. Работы завершены, требуется проверка на месте.",
             "ул. Лесная, 6", "normal", 2, 2, "completed", 24),
    # Служба озеленения
    _request(1021, "Аварийное дерево у детского сада",
             "На территории сада нависает крупная сухая ветка над прогулочной площадкой. Требуется срочная обрезка или спил.",
             "ул. Тихая, 6", "high", 3, 1, "completed", 22),
    _request(1022, "Требуется покос газона на аллее",
             "Трава на аллее выросла выше 30 сантиметров. Нужен покос и уборка скошенной травы на участке примерно 200 метров.",
             "ул. Пушкина, 15", "low", 3, 1, "created", 4),
    _request(1023, "Спилены аварийные ветви, нужен вывоз",
             "После обрезки на обочине остались порубочные остатки. Они занимают часть тротуара и мешают проходу.",
             "ул. Северная, 20", "normal", 3, 2, "in_progress", 10),
    _request(1024, "Сухостой на обочине дороги",
             "На обочине стоят два сухих дерева с наклоном в сторону проезжей части. Нужно обследование и спил.",
             "ул. Вокзальная, 33", "normal", 3, 3, "created", 7),
    _request(1025, "Захламлён газон после ремонта",
             "После ремонта тротуара на газоне остались строительные материалы и грунт. Требуется уборка и восстановление травяного покрова.",
             "ул. Южная, 16", "high", 3, 3, "in_progress", 14),
    _request(1026, "Требуется обработка заражённых деревьев",
             "На листьях заметны признаки заболевания. Нужно обследование и санитарная обработка зелёных насаждений.",
             "ул. Берёзовая, 2", "normal", 3, 4, "completed", 35),
    _request(1027, "Упавшее дерево перекрыло тротуар",
             "После сильного ветра дерево упало на пешеходную дорожку. Проход расчищен, ожидается проверка выполненных работ.",
             "ул. Маяковского, 9", "high", 3, 3, "completed", 40),
    _request(1028, "Ликвидация стихийной свалки на газоне",
             "На газоне складированы строительные отходы. Территория расчищена, заявка ожидает подтверждения.",
             "ул. Западная, 31", "normal", 3, 4, "confirmed", 66),
]


def _iso(moment: datetime) -> str:
    return moment.replace(microsecond=0).isoformat()


@lru_cache(maxsize=1)
def _demo_password_hash() -> str:
    """Хеш общего демо-пароля считается один раз за запуск процесса."""

    return generate_password_hash(DEMO_PASSWORD, method="scrypt")


def seed_database(conn, now: datetime | None = None) -> None:
    """Заполнить пустую базу демонстрационными данными."""

    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).replace(microsecond=0)
    stamp = _iso(now)

    conn.executemany(
        "INSERT INTO roles (code, name, description) VALUES (?, ?, ?)",
        ROLES,
    )
    conn.executemany("INSERT INTO departments (name) VALUES (?)", [(name,) for name in DEPARTMENTS])
    conn.executemany("INSERT INTO districts (name) VALUES (?)", [(name,) for name in DISTRICTS])
    conn.executemany(
        "INSERT INTO work_types (code, name, department_id) VALUES (?, ?, ?)",
        WORK_TYPES,
    )
    conn.executemany(
        "INSERT INTO statuses (code, label, tone, sort_order) VALUES (?, ?, ?, ?)",
        STATUSES,
    )
    conn.executemany(
        "INSERT INTO actions (code, label, description, group_label, sort_order) VALUES (?, ?, ?, ?, ?)",
        ACTIONS,
    )
    conn.executemany(
        """INSERT INTO workflow_transitions
           (id, from_status, to_status, permission_action, label, button_tone, sort_order)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        TRANSITIONS,
    )

    role_ids = {row["code"]: row["id"] for row in conn.execute("SELECT id, code FROM roles")}
    # Один демонстрационный пароль для всех учебных аккаунтов.
    password_hash = _demo_password_hash()
    for login, full_name, position, role_code, department_id, district_id in USERS:
        conn.execute(
            """INSERT INTO users
               (login, password_hash, full_name, position, role_id, department_id, district_id, is_active, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)""",
            (login, password_hash, full_name, position, role_ids[role_code], department_id, district_id, stamp),
        )

    for item in REQUESTS:
        created = now - timedelta(hours=item["hours_ago"])
        if item["status"] == "created":
            updated = created
        else:
            updated = created + timedelta(hours=round(item["hours_ago"] * 0.35, 1))
            updated = min(updated, now)
        conn.execute(
            """INSERT INTO requests
               (id, title, description, address, priority, work_type_id, district_id, status, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                item["id"], item["title"], item["description"], item["address"], item["priority"],
                item["work_type_id"], item["district_id"], item["status"], _iso(created), _iso(updated),
            ),
        )

    for policy in POLICIES:
        conn.execute(
            """INSERT INTO policies
               (title, description, effect, action, conditions, enabled, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, 1, ?, ?)""",
            (
                policy["title"], policy["description"], policy["effect"], policy["action"],
                conditions_to_json(policy["conditions"]), stamp, stamp,
            ),
        )

"""Хранение пользовательских настроек в SQLite
Базовая работа с БД через SQL"""

import sqlite3

DB_PATH = "settings.db"

# Допустимые значения настроек
COUNTRIES = ("ru", "us", "de")
CATEGORIES = ("general", "technology", "sports", "business", "science")
COUNTS = (3, 5, 10)
DEFAULT_SETTINGS = {"country": "us", "category": "general", "count": 5}


def init_db() -> None:
    """Создать таблицу настроек, если её ещё нет"""
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_settings (
                user_id  INTEGER PRIMARY KEY,
                country  TEXT    NOT NULL,
                category TEXT    NOT NULL,
                count    INTEGER NOT NULL
            )
            """
        )


def get_settings(user_id: int) -> dict:
    """Вернуть настройки; при первом обращении создать запись с дефолтными значениями"""
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT country, category, count "
            "FROM user_settings WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO user_settings "
                "(user_id, country, category, count) VALUES (?, ?, ?, ?)",
                (
                    user_id,
                    DEFAULT_SETTINGS["country"],
                    DEFAULT_SETTINGS["category"],
                    DEFAULT_SETTINGS["count"],
                ),
            )
            return dict(DEFAULT_SETTINGS)
    return {"country": row[0], "category": row[1], "count": row[2]}


def set_setting(user_id: int, key: str, value) -> bool:
    """Изменить одну настройку. False, если ключ или значение недопустимы"""
    allowed = {"country": COUNTRIES, "category": CATEGORIES, "count": COUNTS}
    if key not in allowed or value not in allowed[key]:
        return False
    get_settings(user_id)  # Гарантируем, что строка пользователя существует
    # key проверен по списку выше, поэтому подстановка в SQL безопасна
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            f"UPDATE user_settings SET {key} = ? WHERE user_id = ?",
            (value, user_id),
        )
    return True

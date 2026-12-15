
import sqlite3
from pathlib import Path

DB_NAME = Path(__file__).resolve().parent / "yourhr.db"


def get_connection():
    """Создаёт подключение к базе данных с включёнными внешними ключами."""
    connection = sqlite3.connect(DB_NAME)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def add_column_if_not_exists(connection, table, column, definition):
    """Добавляет столбец, если его ещё нет в таблице."""
    columns = [
        row["name"]
        for row in connection.execute(
            f"PRAGMA table_info({table})"
        ).fetchall()
    ]

    if column not in columns:
        connection.execute(
            f"ALTER TABLE {table} ADD COLUMN {column} {definition}"
        )


def create_database():
    """Создаёт структуру базы и безопасно обновляет существующую."""

    connection = get_connection()

    try:
        connection.executescript("""
        CREATE TABLE IF NOT EXISTS companies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            website TEXT,
            description TEXT
        );

        CREATE TABLE IF NOT EXISTS professions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE
        );

        CREATE TABLE IF NOT EXISTS education (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE
        );

        CREATE TABLE IF NOT EXISTS skills (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE
        );

        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            first_name TEXT,
            last_name TEXT,
            profession_id INTEGER,
            education_id INTEGER,
            is_verified INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (profession_id) REFERENCES professions(id),
            FOREIGN KEY (education_id) REFERENCES education(id)
        );

        CREATE TABLE IF NOT EXISTS vacancies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            salary_from REAL,
            salary_to REAL,
            currency TEXT,
            work_format TEXT,
            source TEXT,
            source_url TEXT UNIQUE,
            is_active INTEGER DEFAULT 1,
            published_at TEXT,
            FOREIGN KEY (company_id) REFERENCES companies(id)
        );

        CREATE TABLE IF NOT EXISTS user_skills (
            user_id INTEGER NOT NULL,
            skill_id INTEGER NOT NULL,
            PRIMARY KEY (user_id, skill_id),
            FOREIGN KEY (user_id)
                REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (skill_id)
                REFERENCES skills(id)
        );

        CREATE TABLE IF NOT EXISTS vacancy_skills (
            vacancy_id INTEGER NOT NULL,
            skill_id INTEGER NOT NULL,
            is_required INTEGER DEFAULT 1,
            PRIMARY KEY (vacancy_id, skill_id),
            FOREIGN KEY (vacancy_id)
                REFERENCES vacancies(id) ON DELETE CASCADE,
            FOREIGN KEY (skill_id)
                REFERENCES skills(id)
        );

        CREATE TABLE IF NOT EXISTS saved_vacancies (
            user_id INTEGER NOT NULL,
            vacancy_id INTEGER NOT NULL,
            saved_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, vacancy_id),
            FOREIGN KEY (user_id)
                REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (vacancy_id)
                REFERENCES vacancies(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS email_codes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            code_hash TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            used_at TEXT,
            FOREIGN KEY (user_id)
                REFERENCES users(id) ON DELETE CASCADE
        );

        -- Несколько желаемых должностей одного пользователя.
        CREATE TABLE IF NOT EXISTS user_professions (
            user_id INTEGER NOT NULL,
            profession_id INTEGER NOT NULL,
            PRIMARY KEY (user_id, profession_id),
            FOREIGN KEY (user_id)
                REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (profession_id)
                REFERENCES professions(id) ON DELETE CASCADE
        );

        """)

        # Дополнительные поля профиля.
        add_column_if_not_exists(
            connection,
            "users",
            "work_format",
            "TEXT"
        )

        # Перенос ранее выбранной должности в новую таблицу.
        # Старое поле profession_id оставляем для совместимости.
        connection.execute("""
            INSERT OR IGNORE INTO user_professions (
                user_id,
                profession_id
            )
            SELECT id, profession_id
            FROM users
            WHERE profession_id IS NOT NULL
        """)

        # Индексы для ускорения запросов.
        connection.executescript("""
        CREATE INDEX IF NOT EXISTS idx_vacancies_company
        ON vacancies(company_id);

        CREATE INDEX IF NOT EXISTS idx_vacancies_active
        ON vacancies(is_active);

        CREATE INDEX IF NOT EXISTS idx_user_skills_user
        ON user_skills(user_id);

        CREATE INDEX IF NOT EXISTS idx_user_professions_user
        ON user_professions(user_id);

        CREATE INDEX IF NOT EXISTS idx_saved_vacancies_user
        ON saved_vacancies(user_id);

        CREATE INDEX IF NOT EXISTS idx_email_codes_user
        ON email_codes(user_id);
        """)

        connection.commit()

        print("База данных успешно создана или обновлена!")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    create_database()

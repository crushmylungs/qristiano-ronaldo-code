import sqlite3
from contextlib import contextmanager

from app.core.config import DEMO_ROSTER, GROUP, Settings

TABLES = (
    """CREATE TABLE IF NOT EXISTS groups (
        code TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '',
        archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1))
    )""",
    """CREATE TABLE IF NOT EXISTS students (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        vk_id INTEGER UNIQUE,
        vk_alias TEXT,
        name TEXT NOT NULL,
        group_code TEXT NOT NULL DEFAULT '4415' REFERENCES groups(code),
        is_leader INTEGER NOT NULL DEFAULT 0 CHECK (is_leader IN (0, 1))
    )""",
    """CREATE TABLE IF NOT EXISTS lessons (
        id INTEGER PRIMARY KEY, subject TEXT NOT NULL, starts_at INTEGER NOT NULL,
        closes_at INTEGER NOT NULL, closed_at INTEGER, secret TEXT NOT NULL,
        group_code TEXT NOT NULL DEFAULT '4415'
    )""",
    """CREATE TABLE IF NOT EXISTS attendance (
        lesson_id INTEGER NOT NULL REFERENCES lessons(id), student_id INTEGER NOT NULL,
        name TEXT NOT NULL, status TEXT CHECK (status IN ('present', 'absent')),
        source TEXT CHECK (source IN ('qr', 'manual', 'auto')), marked_at INTEGER,
        PRIMARY KEY (lesson_id, student_id)
    )""",
    "CREATE UNIQUE INDEX IF NOT EXISTS one_open_lesson ON lessons ((1)) WHERE closed_at IS NULL",
    "CREATE UNIQUE INDEX IF NOT EXISTS one_group_leader ON students(group_code) WHERE is_leader = 1",
    "CREATE INDEX IF NOT EXISTS student_groups ON students(group_code)",
)


@contextmanager
def connect(settings: Settings, *, write: bool = False):
    db = sqlite3.connect(settings.db_path, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys = ON")
        # SQLite последовательно проводит изменения списка, отметки и закрытие занятия.
        if write:
            db.execute("BEGIN IMMEDIATE")
        with db:
            yield db
    finally:
        db.close()


def initialize(settings: Settings) -> None:
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    with connect(settings) as db:
        db.execute("PRAGMA journal_mode = WAL")
    with connect(settings, write=True) as db:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version >= 2:
            return
        legacy = version == 0 and bool(db.execute("PRAGMA table_info(students)").fetchall())
        if legacy:
            # Сохраняем ключи старых записей, чтобы история и ручная правка продолжили работать.
            db.execute("ALTER TABLE students RENAME TO students_legacy")
            db.execute("ALTER TABLE attendance RENAME COLUMN vk_id TO student_id")
            db.execute("ALTER TABLE lessons ADD COLUMN group_code TEXT NOT NULL DEFAULT '4415'")
        for statement in TABLES:
            db.execute(statement)
        # Миграция 1→2: колонка коротких VK-имён для существующих баз.
        columns = {row["name"] for row in db.execute("PRAGMA table_info(students)").fetchall()}
        if "vk_alias" not in columns:
            db.execute("ALTER TABLE students ADD COLUMN vk_alias TEXT")
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS students_vk_alias ON students(vk_alias) WHERE vk_alias IS NOT NULL")
        # Группа есть в свежих и унаследованных (v0) базах; в v1 она уже существует.
        if version == 0:
            db.execute("INSERT INTO groups(code) VALUES (?)", (GROUP,))
        if legacy:
            db.execute("INSERT INTO students(id, vk_id, name) SELECT vk_id, vk_id, name FROM students_legacy")
            db.execute("DROP TABLE students_legacy")
            # Удалённый до миграции участник может остаться в историческом снимке.
            if not db.execute("SELECT 1 FROM sqlite_sequence WHERE name='students'").fetchone():
                db.execute("INSERT INTO sqlite_sequence(name, seq) VALUES ('students', 0)")
            db.execute(
                "UPDATE sqlite_sequence SET seq=MAX(seq, COALESCE((SELECT MAX(student_id) FROM attendance), 0)) WHERE name='students'"
            )
        elif version == 0 and settings.mode == "demo":
            db.executemany(
                "INSERT INTO students(id, vk_id, name) VALUES (?, ?, ?)",
                ((vk_id, vk_id, name) for vk_id, name in DEMO_ROSTER),
            )
        if settings.mode == "demo":
            db.execute("UPDATE students SET is_leader=1 WHERE id=? AND group_code=?", (DEMO_ROSTER[0][0], GROUP))
        db.execute("PRAGMA user_version = 2")

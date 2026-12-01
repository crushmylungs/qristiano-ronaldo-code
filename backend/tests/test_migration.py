import sqlite3
from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.core.config import Settings
from app.main import create_app


def test_migrate_old_sqlite_without_losing_reports(tmp_path):
    cfg = Settings("demo", tmp_path / "legacy.sqlite3")
    with sqlite3.connect(cfg.db_path) as db:
        db.executescript("""
            CREATE TABLE students (vk_id INTEGER PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE lessons (id INTEGER PRIMARY KEY, subject TEXT NOT NULL,
              starts_at INTEGER NOT NULL, closes_at INTEGER NOT NULL, closed_at INTEGER, secret TEXT NOT NULL);
            CREATE TABLE attendance (lesson_id INTEGER NOT NULL REFERENCES lessons(id), vk_id INTEGER NOT NULL,
              name TEXT NOT NULL, status TEXT, source TEXT, marked_at INTEGER, PRIMARY KEY (lesson_id, vk_id));
            INSERT INTO students VALUES (900001, 'Студент из старой базы');
            INSERT INTO lessons VALUES (1, 'Старое занятие', 1000, 1060, 1100, 'secret');
            INSERT INTO attendance VALUES (1, 900001, 'Студент из старой базы', 'present', 'qr', 1020);
            INSERT INTO attendance VALUES (1, 999999, 'Выбывший студент', 'absent', 'auto', NULL);
        """)
    teacher = {"X-Demo-User": "teacher"}
    app = create_app(cfg)
    client_opts = {"base_url": "http://localhost", "client": ("127.0.0.1", 12345)}
    with TestClient(app, **client_opts) as client:
        assert client.get("/api/groups/4415", headers=teacher).json()["student_count"] == 1
        new = client.post("/api/groups/4415/students", headers=teacher, json={"name": "Новый студент"})
        assert new.json()["id"] > 999999
        report = client.get("/api/lessons/1/export", headers=teacher)
        assert report.status_code == 200
        sheet = load_workbook(BytesIO(report.content)).active
        assert {sheet["B7"].value, sheet["B8"].value} == {"Студент из старой базы", "Выбывший студент"}
        assert {sheet["D7"].value, sheet["D8"].value} == {"Присутствовал", "Отсутствовал"}
    with TestClient(app, **client_opts) as client:
        assert client.get("/api/groups/4415", headers=teacher).json()["student_count"] == 2

import base64
import hmac
import time
from io import BytesIO
from urllib.parse import urlencode

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.core.config import DEMO_ROSTER, Settings
from app.db.database import connect
from app.main import create_app

TEACHER = {"X-Demo-User": "teacher"}
STUDENT = {"X-Demo-User": str(DEMO_ROSTER[0][0])}


def signed(cfg: Settings, user_id: int, **overrides):
    fields = {"vk_app_id": cfg.vk_app_id, "vk_user_id": user_id, "vk_ts": int(time.time()), "vk_ref": "a b"}
    fields.update(overrides)
    query = urlencode(sorted(fields.items()))
    digest = hmac.digest(cfg.vk_secret.encode(), query.encode(), "sha256")
    return {"X-VK-Launch-Params": f"{query}&sign={base64.urlsafe_b64encode(digest).decode().rstrip('=')}"}


def test_lesson_lifecycle_and_excel(tmp_path):
    cfg = Settings("demo", tmp_path / "demo.sqlite3")
    with TestClient(create_app(cfg), base_url="http://localhost", client=("127.0.0.1", 12345)) as client:
        assert client.get("/api/lessons", headers=STUDENT).status_code == 403
        start = client.post("/api/lessons", headers=TEACHER, json={"subject": "Системный анализ", "minutes": 15})
        assert start.status_code == 201, start.text
        url = f"/api/lessons/{start.json()['id']}"
        assert client.post("/api/lessons", headers=TEACHER, json={"subject": "Дубль"}).status_code == 409
        assert client.get(f"{url}/export", headers=TEACHER).status_code == 409

        view = client.get(url, headers=TEACHER).json()
        lesson_id, token = view["qr"]["fragment"].removeprefix("mark=").split(".")
        mark = {"lesson_id": int(lesson_id), "token": token}
        assert client.post("/api/attendance/mark", headers=STUDENT, json={**mark, "token": "0" * 32}).status_code == 422
        assert client.post("/api/attendance/mark", headers=STUDENT, json=mark).json()["result"] == "present"
        assert client.post("/api/attendance/mark", headers=STUDENT, json=mark).json()["result"] == "already_present"
        manual = f"{url}/students/{DEMO_ROSTER[1][0]}"
        assert client.patch(manual, headers=TEACHER, json={"status": "present"}).status_code == 200

        assert client.post(f"{url}/close", headers=TEACHER).status_code == 200
        assert client.post("/api/attendance/mark", headers=STUDENT, json=mark).status_code == 409
        assert client.get(f"{url}/export", headers=STUDENT).status_code == 403

        # Даже после замены списка группы отчёт содержит состав на момент открытия.
        with connect(cfg, write=True) as db:
            db.execute("DELETE FROM students WHERE vk_id = ?", (DEMO_ROSTER[2][0],))
        report = client.get(f"{url}/export", headers=TEACHER)
        assert report.status_code == 200
        assert report.headers["cache-control"] == "no-store"
        sheet = load_workbook(BytesIO(report.content)).active
        rows = list(sheet.iter_rows(min_row=7, max_row=6 + len(DEMO_ROSTER), values_only=True))
        assert {row[1] for row in rows} == {name for _, name in DEMO_ROSTER}
        assert sum(row[3] == "+" for row in rows) == 2
        assert sum(row[3] == "−" for row in rows) == len(DEMO_ROSTER) - 2

        assert client.patch(manual, headers=TEACHER, json={"status": "absent"}).status_code == 200
        corrected = client.get(f"{url}/export", headers=TEACHER)
        new_sheet = load_workbook(BytesIO(corrected.content)).active
        assert new_sheet["D8"].value == "−"
        assert new_sheet["D8"].fill.fgColor.rgb == "00FFC7CE"
        assert new_sheet["D8"].font.color.rgb == "009C0006"
        assert new_sheet["D7"].value == "+"


def test_vk_roles_signature_and_expiry(tmp_path):
    cfg = Settings("vk", tmp_path / "vk.sqlite3", vk_app_id=42, vk_secret="a-test-secret", teacher_vk_id=7)
    with TestClient(create_app(cfg)) as client:
        with connect(cfg, write=True) as db:
            db.execute("INSERT INTO students(vk_id, name) VALUES (8, 'Тестовый студент')")
        assert client.get("/api/config").json()["demo_users"] == []
        assert client.get("/api/me", headers=TEACHER).status_code == 401
        assert client.get("/api/me", headers=signed(cfg, 7)).json()["role"] == "teacher"
        assert client.get("/api/me", headers=signed(cfg, 8)).json()["role"] == "student"
        assert client.get("/api/me", headers=signed(cfg, 9)).status_code == 403
        assert client.get("/api/me", headers=signed(cfg, 7, vk_app_id=43)).status_code == 401
        assert client.get("/api/me", headers=signed(cfg, 7, vk_ts=1)).status_code == 401
        tampered = {k: v.replace("vk_user_id=8", "vk_user_id=7") for k, v in signed(cfg, 8).items()}
        assert client.get("/api/me", headers=tampered).status_code == 401

        lesson = client.post("/api/lessons", headers=signed(cfg, 7), json={"subject": "Тест"}).json()
        url = f"/api/lessons/{lesson['id']}"
        detail = client.get(url, headers=signed(cfg, 7)).json()
        assert detail["qr"]["vk_url"].startswith("https://vk.com/app42#mark=")
        token = detail["qr"]["fragment"].split(".")[1]
        with connect(cfg, write=True) as db:
            db.execute("UPDATE lessons SET closes_at = 1 WHERE id = ?", (lesson["id"],))
        mark = {"lesson_id": lesson["id"], "token": token}
        assert client.get(url, headers=signed(cfg, 7)).json()["qr"] is None
        assert client.post("/api/attendance/mark", headers=signed(cfg, 8), json=mark).status_code == 409


def test_extra_teacher_can_act_as_student(tmp_path):
    cfg = Settings(
        "vk", tmp_path / "vk2.sqlite3", vk_app_id=42, vk_secret="a-test-secret",
        teacher_vk_id=7, teacher_vk_ids=(99,),
    )
    with TestClient(create_app(cfg)) as client:
        teacher_headers = signed(cfg, 7)
        dual_headers = signed(cfg, 99)
        # Основной преподаватель остаётся чистым преподавателем даже при попытке добавить себя студентом.
        assert client.post(
            "/api/groups/4415/students", headers=teacher_headers, json={"name": "Васильев", "vk_id": "7"}
        ).status_code == 409
        # Доп. преподаватель может быть добавлен как студент.
        created = client.post(
            "/api/groups/4415/students", headers=teacher_headers, json={"name": "Двойная роль", "vk_id": "99"}
        )
        assert created.status_code == 201, created.text
        me = client.get("/api/me", headers=dual_headers).json()
        assert me["role"] == "teacher" and me["alt"]["role"] == "student"
        student_view = client.get("/api/me", headers={**dual_headers, "X-Act-As": "student"}).json()
        assert student_view["role"] == "student" and student_view["name"] == "Двойная роль"
        assert student_view["alt"]["role"] == "teacher"


def test_demo_is_not_available_from_remote_address(tmp_path):
    cfg = Settings("demo", tmp_path / "demo.sqlite3")
    with TestClient(create_app(cfg), base_url="http://localhost") as client:
        assert client.get("/api/config").json()["demo_users"] == []
        assert client.get("/api/me", headers=TEACHER).status_code == 403


def test_group_management_and_qr_isolation(tmp_path):
    cfg = Settings("demo", tmp_path / "demo.sqlite3")
    with TestClient(create_app(cfg), base_url="http://localhost", client=("127.0.0.1", 12345)) as client:
        assert client.get("/api/groups/4415", headers=TEACHER).json()["student_count"] == len(DEMO_ROSTER)
        created = client.post("/api/groups", headers=TEACHER, json={"code": "4416", "title": "Вторая группа"})
        assert created.status_code == 201
        assert client.post("/api/groups", headers=STUDENT, json={"code": "4417"}).status_code == 403
        bulk = client.post("/api/groups/4416/students/bulk", headers=TEACHER, json={
            "names": ["Иванов Иван", "Петрова Анна", "иванов   иван"],
        })
        assert bulk.json() == {"added": 2, "skipped": 1}
        group = client.get("/api/groups/4416", headers=TEACHER).json()
        ivan = next(row for row in group["students"] if row["name"] == "Иванов Иван")
        anna = next(row for row in group["students"] if row["name"] == "Петрова Анна")
        assert ivan["vk_id"] is None
        assert client.patch(f"/api/groups/4416/students/{ivan['id']}", headers=TEACHER, json={
            "name": ivan["name"], "vk_id": "123456789012345678",
        }).status_code == 200
        assert client.patch(f"/api/groups/4416/students/{anna['id']}", headers=TEACHER, json={
            "name": anna["name"], "vk_id": "123456789012345678",
        }).status_code == 409

        set_leader = "/api/groups/4416/leader"
        assert client.put(set_leader, headers=TEACHER, json={"student_id": ivan["id"]}).status_code == 200
        assert client.put(set_leader, headers=TEACHER, json={"student_id": DEMO_ROSTER[0][0]}).status_code == 404
        head = {"X-Demo-User": str(ivan["id"])}
        assert client.get("/api/me", headers=head).json()["role"] == "leader"
        own = client.get("/api/leader/group", headers=head).json()
        assert own["code"] == "4416"
        assert {row["name"] for row in own["students"]} == {"Иванов Иван", "Петрова Анна"}
        assert all("vk_id" not in row for row in own["students"])
        assert client.get("/api/groups/4415", headers=head).status_code == 403

        lesson = client.post("/api/lessons", headers=TEACHER, json={"subject": "Проверка", "group": "4416"}).json()
        url = f"/api/lessons/{lesson['id']}"
        view = client.get(url, headers=TEACHER).json()
        assert len(view["students"]) == 2
        token = view["qr"]["fragment"].split(".")[1]
        payload = {"lesson_id": lesson["id"], "token": token}
        assert client.post("/api/attendance/mark", headers=STUDENT, json=payload).status_code == 403
        assert client.post("/api/attendance/mark", headers=head, json=payload).json()["result"] == "present"

        archive = {"title": "Вторая группа", "archived": True}
        assert client.patch("/api/groups/4416", headers=TEACHER, json=archive).status_code == 409
        assert client.post(f"{url}/close", headers=TEACHER).status_code == 200
        assert client.delete(f"/api/groups/4416/students/{ivan['id']}", headers=TEACHER).status_code == 200
        assert client.get("/api/groups/4416", headers=TEACHER).json()["leader_id"] is None
        assert client.patch("/api/groups/4416", headers=TEACHER, json=archive).json()["archived"]
        assert client.post("/api/lessons", headers=TEACHER, json={"subject": "Тест", "group": "4416"}).status_code == 409
        report = client.get(f"{url}/export", headers=TEACHER)
        assert "attendance-4416-" in report.headers["content-disposition"]
        sheet = load_workbook(BytesIO(report.content)).active
        assert sheet["C7"].value == "4416" and sheet["D7"].value == "+"
        assert client.patch("/api/groups/4416", headers=TEACHER, json={**archive, "archived": False}).status_code == 200

import secrets
import time
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.core.security import Actor, actor, teacher
from app.db.database import connect
from app.schemas.attendance import Correction, Mark, NewLesson
from app.services.attendance import QR_SECONDS, attendance_rows, lesson_summary, qr_token, timestamp, valid_qr
from app.services.excel import MOSCOW, excel_report

router = APIRouter()


def require_lesson(db, lesson_id: int):
    lesson = db.execute("SELECT * FROM lessons WHERE id = ?", (lesson_id,)).fetchone()
    if not lesson:
        raise HTTPException(404, "Занятие не найдено.")
    return lesson


@router.get("/lessons")
def list_lessons(request: Request, _=Depends(teacher)):
    with connect(request.app.state.settings) as db:
        lessons = db.execute("SELECT * FROM lessons ORDER BY id DESC LIMIT 50").fetchall()
    return [lesson_summary(lesson) for lesson in lessons]


@router.post("/lessons", status_code=201)
def start_lesson(payload: NewLesson, request: Request, _=Depends(teacher)):
    subject = payload.subject.strip()
    if not subject:
        raise HTTPException(422, "Введите название занятия.")
    with connect(request.app.state.settings, write=True) as db:
        if db.execute("SELECT 1 FROM lessons WHERE closed_at IS NULL").fetchone():
            raise HTTPException(409, "Сначала завершите предыдущее занятие.")
        group = db.execute("SELECT archived FROM groups WHERE code=?", (payload.group,)).fetchone()
        if group is None or group["archived"]:
            raise HTTPException(409, "Выберите действующую группу.")
        if not db.execute("SELECT 1 FROM students WHERE group_code=? LIMIT 1", (payload.group,)).fetchone():
            raise HTTPException(409, "В группе пока нет студентов. Загрузите список группы.")
        now = int(time.time())
        lesson_id = db.execute(
            "INSERT INTO lessons(subject, starts_at, closes_at, secret, group_code) VALUES (?, ?, ?, ?, ?)",
            (subject, now, now + payload.minutes * 60, secrets.token_hex(32), payload.group),
        ).lastrowid
        # Снимок состава группы сохраняет старые отчёты после изменений в списке.
        db.execute(
            "INSERT INTO attendance(lesson_id, student_id, name) SELECT ?, id, name FROM students WHERE group_code=?",
            (lesson_id, payload.group),
        )
        return lesson_summary(require_lesson(db, lesson_id), now)


@router.get("/lessons/{lesson_id}")
def get_lesson(lesson_id: int, request: Request, _=Depends(teacher)):
    cfg = request.app.state.settings
    with connect(cfg) as db:
        db.execute("BEGIN")
        lesson = require_lesson(db, lesson_id)
        rows = attendance_rows(db, lesson_id)
    now = int(time.time())
    view = lesson_summary(lesson, now)
    view["students"] = [
        {"id": row["student_id"], "name": row["name"], "status": row["status"],
         "source": row["source"], "marked_at": timestamp(row["marked_at"])}
        for row in rows
    ]
    if view["accepts_marks"]:
        token = qr_token(lesson["secret"], now // QR_SECONDS)
        view["qr"] = {
            "fragment": f"mark={lesson_id}.{token}",
            "vk_url": f"https://vk.com/app{cfg.vk_app_id}#mark={lesson_id}.{token}" if cfg.mode == "vk" else None,
            "rotates_in": QR_SECONDS - now % QR_SECONDS,
        }
    else:
        view["qr"] = None
    return view


@router.post("/attendance/mark")
def mark(payload: Mark, request: Request, user: Actor = Depends(actor)):
    if user.student_id is None:
        raise HTTPException(403, "Для отметки нужен аккаунт студента.")
    with connect(request.app.state.settings, write=True) as db:
        lesson = require_lesson(db, payload.lesson_id)
        if user.group != lesson["group_code"]:
            raise HTTPException(403, "Этот QR-код предназначен для другой группы.")
        now = int(time.time())
        if lesson["closed_at"] is not None or now >= lesson["closes_at"]:
            raise HTTPException(409, "Приём отметок завершён. Обратитесь к преподавателю.")
        if not valid_qr(lesson["secret"], payload.token, now):
            raise HTTPException(422, "QR-код устарел или неверен. Отсканируйте код с экрана заново.")
        row = db.execute(
            "SELECT status FROM attendance WHERE lesson_id = ? AND student_id = ?", (payload.lesson_id, user.student_id)
        ).fetchone()
        if not row:
            raise HTTPException(403, "Вас нет в списке этого занятия.")
        if row["status"] == "present":
            return {"result": "already_present", "subject": lesson["subject"]}
        if row["status"] == "absent":
            raise HTTPException(409, "Статус установлен преподавателем. Обратитесь к нему.")
        db.execute(
            """UPDATE attendance SET status='present', source='qr', marked_at=?
               WHERE lesson_id=? AND student_id=?""",
            (now, payload.lesson_id, user.student_id),
        )
        return {"result": "present", "subject": lesson["subject"]}


@router.patch("/lessons/{lesson_id}/students/{student_id}")
def correct(lesson_id: int, student_id: int, payload: Correction, request: Request, _=Depends(teacher)):
    with connect(request.app.state.settings, write=True) as db:
        require_lesson(db, lesson_id)
        result = db.execute(
            """UPDATE attendance SET status=?, source='manual', marked_at=?
               WHERE lesson_id=? AND student_id=?""",
            (payload.status, int(time.time()) if payload.status == "present" else None, lesson_id, student_id),
        )
        if not result.rowcount:
            raise HTTPException(404, "Студент не найден в списке занятия.")
    return {"ok": True}


@router.post("/lessons/{lesson_id}/close")
def close(lesson_id: int, request: Request, _=Depends(teacher)):
    with connect(request.app.state.settings, write=True) as db:
        lesson = require_lesson(db, lesson_id)
        if lesson["closed_at"] is None:
            db.execute("UPDATE lessons SET closed_at = ? WHERE id = ?", (int(time.time()), lesson_id))
            db.execute(
                "UPDATE attendance SET status='absent', source='auto' WHERE lesson_id=? AND status IS NULL",
                (lesson_id,),
            )
        return lesson_summary(require_lesson(db, lesson_id))


@router.get("/lessons/{lesson_id}/export")
def export(lesson_id: int, request: Request, _=Depends(teacher)):
    with connect(request.app.state.settings) as db:
        db.execute("BEGIN")
        lesson = require_lesson(db, lesson_id)
        if lesson["closed_at"] is None:
            raise HTTPException(409, "Сначала завершите отметку.")
        rows = attendance_rows(db, lesson_id)
    date = datetime.fromtimestamp(lesson["starts_at"], MOSCOW).strftime("%Y-%m-%d")
    filename = f"attendance-{lesson['group_code']}-{date}-{lesson_id}.xlsx"
    return Response(
        excel_report(lesson, rows),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

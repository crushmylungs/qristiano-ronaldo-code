import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.security import Actor, actor, teacher
from app.db.database import connect
from app.schemas.groups import BulkMembers, GroupUpdate, LeaderInput, MemberInput, NewGroup

router = APIRouter()

GROUP_QUERY = """
    SELECT g.*, leader.id AS leader_id, leader.name AS leader_name,
        (SELECT COUNT(*) FROM students s WHERE s.group_code = g.code) AS student_count
    FROM groups g LEFT JOIN students leader ON leader.group_code=g.code AND leader.is_leader=1
"""


def group_data(row) -> dict:
    data = dict(row)
    data["archived"] = bool(data["archived"])
    return data


def require_group(db, code: str, *, active=False):
    row = db.execute(GROUP_QUERY + " WHERE g.code=?", (code,)).fetchone()
    if row is None:
        raise HTTPException(404, "Группа не найдена.")
    if active and row["archived"]:
        raise HTTPException(409, "Сначала восстановите группу из архива.")
    return row


def get_members(db, code: str):
    return db.execute(
        "SELECT id, name, vk_id, is_leader FROM students WHERE group_code=? ORDER BY name, id", (code,)
    ).fetchall()


@router.get("/groups")
def list_groups(request: Request, _=Depends(teacher)):
    with connect(request.app.state.settings) as db:
        rows = db.execute(GROUP_QUERY + " ORDER BY g.archived, g.code").fetchall()
    return [group_data(row) for row in rows]


@router.post("/groups", status_code=201)
def create_group(payload: NewGroup, request: Request, _=Depends(teacher)):
    with connect(request.app.state.settings, write=True) as db:
        if db.execute("SELECT 1 FROM groups WHERE code=?", (payload.code,)).fetchone():
            raise HTTPException(409, "Группа с таким номером уже существует.")
        db.execute("INSERT INTO groups(code, title) VALUES (?, ?)", (payload.code, payload.title))
        return group_data(require_group(db, payload.code))


@router.get("/groups/{code}")
def get_group(code: str, request: Request, _=Depends(teacher)):
    with connect(request.app.state.settings) as db:
        db.execute("BEGIN")
        group = group_data(require_group(db, code))
        group["students"] = [
            {**dict(row), "vk_id": str(row["vk_id"]) if row["vk_id"] is not None else None}
            for row in get_members(db, code)
        ]
        return group


@router.patch("/groups/{code}")
def update_group(code: str, payload: GroupUpdate, request: Request, _=Depends(teacher)):
    with connect(request.app.state.settings, write=True) as db:
        require_group(db, code)
        if payload.archived and db.execute(
            "SELECT 1 FROM lessons WHERE group_code=? AND closed_at IS NULL", (code,)
        ).fetchone():
            raise HTTPException(409, "Перед архивацией завершите занятие этой группы.")
        db.execute("UPDATE groups SET title=?, archived=? WHERE code=?", (payload.title, payload.archived, code))
        return group_data(require_group(db, code))


def validate_vk_id(cfg, vk_id):
    if vk_id is not None and vk_id == cfg.teacher_vk_id:
        raise HTTPException(409, "Этот VK ID принадлежит преподавателю.")


@router.post("/groups/{code}/students", status_code=201)
def create_member(code: str, payload: MemberInput, request: Request, _=Depends(teacher)):
    cfg = request.app.state.settings
    validate_vk_id(cfg, payload.vk_id)
    try:
        with connect(cfg, write=True) as db:
            require_group(db, code, active=True)
            student_id = db.execute(
                "INSERT INTO students(group_code, name, vk_id) VALUES (?, ?, ?)",
                (code, payload.name, payload.vk_id),
            ).lastrowid
            return {"id": student_id}
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Этот VK ID уже привязан к студенту.") from None


@router.post("/groups/{code}/students/bulk", status_code=201)
def bulk_members(code: str, payload: BulkMembers, request: Request, _=Depends(teacher)):
    with connect(request.app.state.settings, write=True) as db:
        require_group(db, code, active=True)
        def name_key(name):
            return " ".join(name.casefold().split())

        existing = {name_key(row["name"]) for row in get_members(db, code)}
        added = 0
        for name in payload.names:
            key = name_key(name)
            if key not in existing:
                db.execute("INSERT INTO students(group_code, name) VALUES (?, ?)", (code, name))
                existing.add(key)
                added += 1
        return {"added": added, "skipped": len(payload.names) - added}


@router.patch("/groups/{code}/students/{student_id}")
def update_member(code: str, student_id: int, payload: MemberInput, request: Request, _=Depends(teacher)):
    cfg = request.app.state.settings
    validate_vk_id(cfg, payload.vk_id)
    try:
        with connect(cfg, write=True) as db:
            require_group(db, code, active=True)
            result = db.execute(
                "UPDATE students SET name=?, vk_id=? WHERE id=? AND group_code=?",
                (payload.name, payload.vk_id, student_id, code),
            )
            if not result.rowcount:
                raise HTTPException(404, "Студент не найден в группе.")
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Этот VK ID уже привязан к студенту.") from None
    return {"ok": True}


@router.delete("/groups/{code}/students/{student_id}")
def remove_member(code: str, student_id: int, request: Request, _=Depends(teacher)):
    with connect(request.app.state.settings, write=True) as db:
        require_group(db, code, active=True)
        result = db.execute("DELETE FROM students WHERE id=? AND group_code=?", (student_id, code))
        if not result.rowcount:
            raise HTTPException(404, "Студент не найден в группе.")
    return {"ok": True}


@router.put("/groups/{code}/leader")
def set_leader(code: str, payload: LeaderInput, request: Request, _=Depends(teacher)):
    with connect(request.app.state.settings, write=True) as db:
        require_group(db, code, active=True)
        db.execute("UPDATE students SET is_leader=0 WHERE group_code=? AND is_leader=1", (code,))
        if payload.student_id is not None:
            result = db.execute(
                "UPDATE students SET is_leader=1 WHERE id=? AND group_code=?", (payload.student_id, code)
            )
            if not result.rowcount:
                raise HTTPException(404, "Выберите старосту из этой группы.")
    return {"ok": True}


@router.get("/leader/group")
def leader_group(request: Request, user: Actor = Depends(actor)):
    if user.role != "leader":
        raise HTTPException(403, "Этот раздел доступен старосте.")
    with connect(request.app.state.settings) as db:
        db.execute("BEGIN")
        group = db.execute(
            """SELECT g.code, g.title FROM groups g JOIN students s ON s.group_code=g.code
               WHERE g.archived=0 AND s.is_leader=1 AND s.id=?""", (user.student_id,)
        ).fetchone()
        if not group:
            raise HTTPException(403, "Этот раздел доступен старосте.")
        members = db.execute(
            "SELECT id, name, is_leader FROM students WHERE group_code=? ORDER BY name, id", (group["code"],)
        ).fetchall()
        return {**dict(group), "students": [dict(row) for row in members]}

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.security import Actor, actor, teacher
from app.core.vk_alias import parse_vk_identifier, resolve_screen_names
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
        "SELECT id, name, vk_id, vk_alias, is_leader FROM students WHERE group_code=? ORDER BY name, id", (code,)
    ).fetchall()


def member_view(row) -> dict:
    """vk_id в ответе — то, что ввёл преподаватель: число или короткое имя."""
    data = dict(row)
    if data.get("vk_alias"):
        data["vk_id"] = data["vk_alias"]
    elif data["vk_id"] is not None:
        data["vk_id"] = str(data["vk_id"])
    else:
        data["vk_id"] = None
    return data


def teacher_vk_conflicts(cfg, vk_id: str | None) -> bool:
    """Преподаватель не может быть студентом: сравниваем число и короткое имя учителя."""
    if vk_id is None:
        return False
    ref = parse_vk_identifier(vk_id)
    if ref.kind == "numeric":
        return int(ref.value) == cfg.teacher_vk_id or int(ref.value) in cfg.teacher_vk_ids
    if ref.kind == "screen":
        return bool(cfg.teacher_screen_name) and ref.value == cfg.teacher_screen_name
    return False


def prepare_vk_ids(cfg, db, items: list[tuple[int, str | None]]) -> dict[int, str | None]:
    """Разбирает введённые VK ID и проверяет конфликты. Возвращает: «число», «короткое имя» или None.

    Короткое имя при наличии VK_SERVICE_TOKEN сразу превращается в числовой VK ID;
    без токена сохраняется как есть и привязывается при первом входе студента.
    """
    screens: list[str] = []
    for _, vk_id in items:
        ref = parse_vk_identifier(vk_id)
        if ref.kind == "screen":
            screens.append(ref.value)
    resolved = resolve_screen_names(screens, cfg)
    numbers: dict[int, int] = {}
    aliases: dict[int, str] = {}
    for student_id, vk_id in items:
        ref = parse_vk_identifier(vk_id)
        if ref.kind == "numeric":
            numbers[student_id] = int(ref.value)
        elif ref.kind == "screen" and ref.value in resolved:
            numbers[student_id] = resolved[ref.value]
        elif ref.kind == "screen":
            aliases[student_id] = ref.value
        elif ref.kind == "invalid":
            raise HTTPException(422, "Некорректный VK ID или ссылка на профиль.")
    if cfg.teacher_vk_id and any(number == cfg.teacher_vk_id for number in numbers.values()):
        raise HTTPException(409, "Этот VK ID принадлежит преподавателю.")
    if any(number in cfg.teacher_vk_ids for number in numbers.values()):
        raise HTTPException(409, "Этот VK ID принадлежит преподавателю.")
    if len(set(numbers.values())) != len(numbers):
        raise HTTPException(409, "Этот VK ID уже привязан к студенту.")
    if len(set(aliases.values())) != len(aliases):
        raise HTTPException(409, "Эта короткая ссылка уже привязана к студенту.")
    for student_id, number in numbers.items():
        if db.execute("SELECT 1 FROM students WHERE vk_id=? AND id<>?", (number, student_id)).fetchone():
            raise HTTPException(409, "Этот VK ID уже привязан к студенту.")
        if db.execute("SELECT 1 FROM students WHERE vk_alias=? AND id<>?", (f"id{number}", student_id)).fetchone():
            raise HTTPException(409, "Эта короткая ссылка уже привязана к студенту.")
    for student_id, alias in aliases.items():
        if db.execute("SELECT 1 FROM students WHERE vk_alias=? AND id<>?", (alias, student_id)).fetchone():
            raise HTTPException(409, "Эта короткая ссылка уже привязана к студенту.")
    prepared: dict[int, str | None] = {}
    for student_id, _ in items:
        if student_id in numbers:
            prepared[student_id] = str(numbers[student_id])
        elif student_id in aliases:
            prepared[student_id] = aliases[student_id]
        else:
            prepared[student_id] = None
    return prepared


def apply_member_vk(db, student_id: int, value: str | None) -> None:
    """Записывает разобранный идентификатор: число в vk_id, короткое имя в vk_alias."""
    ref = parse_vk_identifier(value)
    if ref.kind == "numeric":
        db.execute("UPDATE students SET vk_id=?, vk_alias=NULL WHERE id=?", (int(ref.value), student_id))
    elif ref.kind == "screen":
        db.execute("UPDATE students SET vk_id=NULL, vk_alias=? WHERE id=?", (ref.value, student_id))
    else:
        db.execute("UPDATE students SET vk_id=NULL, vk_alias=NULL WHERE id=?", (student_id,))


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
        group["students"] = [member_view(row) for row in get_members(db, code)]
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


@router.post("/groups/{code}/students", status_code=201)
def create_member(code: str, payload: MemberInput, request: Request, _=Depends(teacher)):
    cfg = request.app.state.settings
    if teacher_vk_conflicts(cfg, payload.vk_id):
        raise HTTPException(409, "Этот VK ID принадлежит преподавателю.")
    try:
        with connect(cfg, write=True) as db:
            require_group(db, code, active=True)
            student_id = db.execute(
                "INSERT INTO students(group_code, name) VALUES (?, ?)", (code, payload.name)
            ).lastrowid
            value = prepare_vk_ids(cfg, db, [(student_id, payload.vk_id)])[student_id]
            apply_member_vk(db, student_id, value)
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
    if teacher_vk_conflicts(cfg, payload.vk_id):
        raise HTTPException(409, "Этот VK ID принадлежит преподавателю.")
    try:
        with connect(cfg, write=True) as db:
            require_group(db, code, active=True)
            result = db.execute(
                "UPDATE students SET name=? WHERE id=? AND group_code=?",
                (payload.name, student_id, code),
            )
            if not result.rowcount:
                raise HTTPException(404, "Студент не найден в группе.")
            value = prepare_vk_ids(cfg, db, [(student_id, payload.vk_id)])[student_id]
            apply_member_vk(db, student_id, value)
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

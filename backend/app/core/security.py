import base64
import hashlib
import hmac
import logging
import re
import sqlite3
import time
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode

from fastapi import Depends, HTTPException, Request

from app.core.config import TEACHER_NAME, Settings
from app.db.database import connect

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Actor:
    role: str
    student_id: int | None
    name: str
    group: str | None = None
    alt_role: str | None = None
    alt_name: str | None = None
    alt_group: str | None = None


def verified_vk_id(raw: str, settings: Settings) -> int:
    error = HTTPException(401, "Не удалось проверить вход ВКонтакте. Откройте мини-приложение заново.")
    try:
        pairs = parse_qsl(raw, keep_blank_values=True, max_num_fields=100)
        params = dict(pairs)
        if len(params) != len(pairs):
            raise error
        signature = params.get("sign", "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", signature):
            raise error
        canonical = urlencode(sorted((k, v) for k, v in pairs if k.startswith("vk_")))
        digest = hmac.digest(settings.vk_secret.encode(), canonical.encode(), hashlib.sha256)
        expected = base64.urlsafe_b64encode(digest).decode().rstrip("=")
        now = int(time.time())
        if (
            not hmac.compare_digest(expected, signature)
            or int(params["vk_app_id"]) != settings.vk_app_id
            or not now - 86400 <= int(params["vk_ts"]) <= now + 60
        ):
            raise error
        user_id = int(params["vk_user_id"])
        if not 0 < user_id < 2**63:
            raise error
        return user_id
    except (KeyError, ValueError):
        raise error from None


def demo_request(request: Request) -> bool:
    return request.url.hostname in {"localhost", "127.0.0.1", "::1"} and (
        request.client is not None and request.client.host in {"127.0.0.1", "::1"}
    )


def actor(request: Request) -> Actor:
    cfg: Settings = request.app.state.settings
    if cfg.mode == "demo":
        if not demo_request(request):
            raise HTTPException(403, "Демонстрация доступна только на этом компьютере.")
        choice = request.headers.get("X-Demo-User", "")
        if choice == "teacher":
            return Actor("teacher", None, TEACHER_NAME)
        if not re.fullmatch(r"[0-9]{1,19}", choice) or int(choice) >= 2**63:
            raise HTTPException(401, "Выберите участника демонстрации.")
        column, value = "s.id", int(choice)
    else:
        vk_id = verified_vk_id(request.headers.get("X-VK-Launch-Params", ""), cfg)
        if vk_id == cfg.teacher_vk_id or vk_id in cfg.teacher_vk_ids:
            # Основной преподаватель — только преподаватель; доп. (разработчики) могут совмещать роли.
            student = _find_student(cfg, vk_id) if vk_id != cfg.teacher_vk_id else None
            if student is None:
                return Actor("teacher", None, TEACHER_NAME)
            if request.headers.get("X-Act-As", "") == "student":
                role = "leader" if student["is_leader"] else "student"
                return Actor(role, student["id"], student["name"], student["group_code"], "teacher", TEACHER_NAME, None)
            return Actor("teacher", None, TEACHER_NAME, None, "student", student["name"], student["group_code"])
        student = _find_student(cfg, vk_id)
        if student is None:
            logger.warning("VK-вход без привязки: vk_id=%s нет в активных списках (и авто-привязка не сработала)", vk_id)
            raise HTTPException(403, "Ваш аккаунт не привязан к активной группе. Обратитесь к преподавателю.")
        return Actor("leader" if student["is_leader"] else "student", student["id"], student["name"], student["group_code"])

    with connect(cfg) as db:
        student = db.execute(
            f"""SELECT s.* FROM students s JOIN groups g ON g.code=s.group_code
                WHERE {column}=? AND g.archived=0""", (value,)
        ).fetchone()
    if not student:
        raise HTTPException(403, "Ваш аккаунт не привязан к активной группе. Обратитесь к преподавателю.")
    return Actor("leader" if student["is_leader"] else "student", student["id"], student["name"], student["group_code"])


def _find_student(cfg: Settings, vk_id: int):
    """Ищет студента по числу или короткому имени; без токена привязывает имя к номеру при первом входе."""
    with connect(cfg) as db:
        student = db.execute(
            """SELECT s.* FROM students s JOIN groups g ON g.code=s.group_code
               WHERE s.vk_id=? AND g.archived=0""", (vk_id,)
        ).fetchone()
        if student is not None:
            return student
        rows = db.execute(
            """SELECT s.* FROM students s JOIN groups g ON g.code=s.group_code
               WHERE s.vk_id IS NULL AND s.vk_alias IS NOT NULL AND g.archived=0"""
        ).fetchall()
        candidates = [row for row in rows if row["vk_alias"] in {f"id{vk_id}", str(vk_id)}]
        if candidates:
            return candidates[0]
    from app.core.vk_alias import screen_names_for_ids

    screen = screen_names_for_ids([vk_id], cfg).get(vk_id)
    if not screen:
        logger.warning("Авто-привязка vk_id=%s: VK не вернул короткое имя (нет токена или профиля)", vk_id)
        return None
    with connect(cfg, write=True) as db:
        row = db.execute(
            """SELECT s.* FROM students s JOIN groups g ON g.code=s.group_code
               WHERE s.vk_alias=? AND s.vk_id IS NULL AND g.archived=0""", (screen,)
        ).fetchone()
        if row is None:
            return None
        try:
            db.execute("UPDATE students SET vk_id=?, vk_alias=NULL WHERE id=?", (vk_id, row["id"]))
        except sqlite3.IntegrityError:
            return None
    logger.info("Авто-привязка: vk_id=%s (короткое имя %s) закреплён за студентом id=%s", vk_id, screen, row["id"])
    return row


def teacher(user: Actor = Depends(actor)) -> Actor:
    if user.role != "teacher":
        raise HTTPException(403, "Эта функция доступна преподавателю.")
    return user

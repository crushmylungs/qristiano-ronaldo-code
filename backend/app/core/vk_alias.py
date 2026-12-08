"""Разбор VK-идентификаторов и резолв коротких имён через VK API.

Преподаватель может вставить в карточку студента число, короткое имя
(gottamtears13) или ссылку на профиль vk.com. Для превращения короткого
имени в числовой VK ID достаточно добавить VK_SERVICE_TOKEN в backend/.env
(сервисный ключ приложения VK); без токена имя сохраняется как есть и
привязывается к номеру автоматически при первом входе студента.
"""
import json
import re
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass

from app.core.config import Settings

SCREEN_NAME_RE = re.compile(r"^[a-z][a-z0-9_.]{1,63}$")
NUMERIC_RE = re.compile(r"^[0-9]{1,19}$")
VK_API = "https://api.vk.com/method/users.get"
_CACHE_TTL = 3600.0
_MISS_TTL = 600.0
_id_cache: dict[str, tuple[int, float]] = {}  # короткое имя → VK ID
_name_cache: dict[int, tuple[str, float]] = {}  # VK ID → короткое имя
_missed_names: dict[str, float] = {}
_missed_ids: dict[int, float] = {}


@dataclass(frozen=True)
class VkRef:
    """Разобранный идентификатор: empty — пусто, numeric — число, screen — короткое имя."""

    kind: str
    value: str = ""


def parse_vk_identifier(raw: str | None) -> VkRef:
    """Принимает число, короткое имя или ссылку на профиль и приводит к одному виду."""
    if raw is None:
        return VkRef("empty")
    value = raw.strip().rstrip("/").split("?", 1)[0]
    if "/" in value:
        value = value.rsplit("/", 1)[-1]
    value = value.strip().lower()
    if not value:
        return VkRef("empty")
    if value.startswith("id") and NUMERIC_RE.fullmatch(value[2:]):
        return VkRef("numeric", value[2:])
    if NUMERIC_RE.fullmatch(value):
        return VkRef("numeric", value)
    if SCREEN_NAME_RE.fullmatch(value):
        return VkRef("screen", value)
    return VkRef("invalid", value)


def _users_get(user_ids: str, settings: Settings) -> list[dict]:
    if not settings.vk_service_token.strip():
        return []
    query = urllib.parse.urlencode({
        "user_ids": user_ids,
        "fields": "screen_name",
        "access_token": settings.vk_service_token.strip(),
        "v": "5.199",
    })
    try:
        request = urllib.request.Request(f"{VK_API}?{query}", headers={"User-Agent": "otmetka/1.0"})
        with urllib.request.urlopen(request, timeout=10) as response:
            payload = json.load(response)
        return payload.get("response") or []
    except Exception:
        return []  # сбой сети или лимиты VK не должны ломать сохранение и отметку


def resolve_screen_names(screen_names: list[str], settings: Settings) -> dict[str, int]:
    """Короткое имя → числовой VK ID (пустой словарь без токена или при сбое)."""
    now = time.monotonic()
    result: dict[str, int] = {}
    pending: list[str] = []
    for name in dict.fromkeys(item.strip().lower() for item in screen_names if item.strip()):
        cached = _id_cache.get(name)
        if cached and now - cached[1] < _CACHE_TTL:
            result[name] = cached[0]
        elif now - _missed_names.get(name, 0.0) >= _MISS_TTL:
            pending.append(name)
    for item in _users_get(",".join(pending), settings):
        name = str(item.get("screen_name") or "").strip().lower()
        vk_id = item.get("id")
        if item.get("deactivated") or not name or not isinstance(vk_id, int) or not 0 < vk_id < 2**63:
            continue
        _id_cache[name] = (vk_id, now)
        result[name] = vk_id
    for name in pending:
        if name not in result:
            _missed_names[name] = now
    return result


def screen_names_for_ids(user_ids: list[int], settings: Settings) -> dict[int, str]:
    """Числовой VK ID → короткое имя профиля (для привязки аккаунта при первом входе)."""
    now = time.monotonic()
    result: dict[int, str] = {}
    pending: list[int] = []
    for vk_id in dict.fromkeys(user_ids):
        cached = _name_cache.get(vk_id)
        if cached and now - cached[1] < _CACHE_TTL:
            result[vk_id] = cached[0]
        elif now - _missed_ids.get(vk_id, 0.0) >= _MISS_TTL:
            pending.append(vk_id)
    for item in _users_get(",".join(map(str, pending)), settings):
        vk_id = item.get("id")
        name = str(item.get("screen_name") or "").strip().lower()
        if item.get("deactivated") or not isinstance(vk_id, int) or not SCREEN_NAME_RE.fullmatch(name):
            continue
        _name_cache[vk_id] = (name, now)
        result[vk_id] = name
    for vk_id in pending:
        if vk_id not in result:
            _missed_ids[vk_id] = now
    return result

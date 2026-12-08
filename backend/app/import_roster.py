"""Импорт подтверждённого списка группы: python -m app.import_roster roster.csv.

Первая колонка — VK ID (число, короткое имя gottamtears13 или ссылка vk.com/...),
вторая — ФИО. Короткие имена при наличии VK_SERVICE_TOKEN сразу превращаются в числа.
"""
import argparse
import csv
import re
import sys
from io import TextIOWrapper
from pathlib import Path

from app.core.config import GROUP, read_settings
from app.core.vk_alias import parse_vk_identifier, resolve_screen_names
from app.db.database import connect, initialize


def main():
    parser = argparse.ArgumentParser(description="Заменить список группы из CSV: vk_id,full_name")
    parser.add_argument("csv", help="Путь к CSV или - для чтения из стандартного ввода")
    parser.add_argument("--group", default=GROUP, help="Номер существующей группы (по умолчанию 4415)")
    args = parser.parse_args()
    group = args.group.strip().upper()
    if not re.fullmatch(r"[A-Z0-9-]{1,16}", group):
        parser.error("Неверный номер группы.")
    cfg = read_settings()
    cfg.validate()
    if cfg.mode != "vk":
        parser.error("Импорт реального списка доступен только в режиме vk.")
    roster = {}
    try:
        source = (TextIOWrapper(sys.stdin.buffer, encoding="utf-8-sig", newline="")
                  if args.csv == "-" else Path(args.csv).open(encoding="utf-8-sig", newline=""))
        with source:
            reader = csv.DictReader(source)
            if sorted(reader.fieldnames or []) != ["full_name", "vk_id"]:
                raise ValueError("Ожидаются колонки vk_id,full_name.")
            for number, row in enumerate(reader, 2):
                try:
                    name = (row["full_name"] or "").strip()
                    ref = parse_vk_identifier(row["vk_id"] or "")
                    if None in row or ref.kind not in {"numeric", "screen"} or not 1 <= len(name) <= 160 or ref.value in roster:
                        raise ValueError
                    if ref.kind == "numeric" and not 0 < int(ref.value) < 2**63:
                        raise ValueError
                except ValueError:
                    raise ValueError(f"Неверная или повторная запись в строке {number}.") from None
                roster[ref.value] = name
        if not roster:
            raise ValueError("Файл не содержит студентов.")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    resolved = resolve_screen_names(list(roster), cfg)
    entries: dict[int, str] = {}
    pending: dict[str, str] = {}
    for key, name in roster.items():
        if re.fullmatch(r"[0-9]{1,19}", key):
            entries[int(key)] = name
        elif key in resolved:
            entries[resolved[key]] = name
        else:
            pending[key] = name
    if cfg.teacher_vk_id and cfg.teacher_vk_id in entries or any(vk in cfg.teacher_vk_ids for vk in entries):
        parser.error("Один из VK ID принадлежит преподавателю.")
    initialize(cfg)
    with connect(cfg, write=True) as db:
        if not db.execute("SELECT 1 FROM groups WHERE code=? AND archived=0", (group,)).fetchone():
            parser.error("Указанная группа не найдена или находится в архиве.")
        if db.execute("SELECT 1 FROM lessons WHERE group_code=? AND closed_at IS NULL", (group,)).fetchone():
            parser.error("Сначала завершите текущее занятие этой группы.")
        accounts = {row["vk_id"]: row["group_code"] for row in db.execute("SELECT vk_id, group_code FROM students WHERE vk_id IS NOT NULL")}
        if any(vk_id in accounts and accounts[vk_id] != group for vk_id in entries):
            parser.error("Один из VK ID уже используется в другой группе.")
        old_members = db.execute("SELECT id, vk_id, vk_alias FROM students WHERE group_code=?", (group,)).fetchall()
        db.executemany("DELETE FROM students WHERE id=?",
                       ((row["id"],) for row in old_members
                        if not (row["vk_id"] in entries or (row["vk_alias"] or "") in pending)))
        db.executemany(
            """INSERT INTO students(group_code, vk_id, name) VALUES (?, ?, ?)
               ON CONFLICT(vk_id) DO UPDATE SET name=excluded.name""",
            ((group, vk_id, name) for vk_id, name in entries.items()),
        )
        for alias, name in pending.items():
            db.execute("DELETE FROM students WHERE group_code=? AND vk_alias=?", (group, alias))
            db.execute("INSERT INTO students(group_code, vk_alias, name) VALUES (?, ?, ?)", (group, alias, name))
    total = len(entries) + len(pending)
    waiting = f", ждут привязки: {len(pending)}" if pending else ""
    print(f"Группа {group}: загружено студентов — {total}{waiting}.")


if __name__ == "__main__":
    main()

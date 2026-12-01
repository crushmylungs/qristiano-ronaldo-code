"""Импорт подтверждённого списка группы: python -m app.import_roster roster.csv."""
import argparse
import csv
import re
import sys
from io import TextIOWrapper
from pathlib import Path

from app.core.config import GROUP, read_settings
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
                    vk_id = int(row["vk_id"] or "")
                    name = (row["full_name"] or "").strip()
                    if None in row or not 0 < vk_id < 2**63 or not 1 <= len(name) <= 160 or vk_id == cfg.teacher_vk_id or vk_id in roster:
                        raise ValueError
                except ValueError:
                    raise ValueError(f"Неверная или повторная запись в строке {number}.") from None
                roster[vk_id] = name
        if not roster:
            raise ValueError("Файл не содержит студентов.")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    initialize(cfg)
    with connect(cfg, write=True) as db:
        if not db.execute("SELECT 1 FROM groups WHERE code=? AND archived=0", (group,)).fetchone():
            parser.error("Указанная группа не найдена или находится в архиве.")
        if db.execute("SELECT 1 FROM lessons WHERE group_code=? AND closed_at IS NULL", (group,)).fetchone():
            parser.error("Сначала завершите текущее занятие этой группы.")
        accounts = {row["vk_id"]: row["group_code"] for row in db.execute("SELECT vk_id, group_code FROM students")}
        if any(vk_id in accounts and accounts[vk_id] != group for vk_id in roster):
            parser.error("Один из VK ID уже используется в другой группе.")
        old_members = db.execute("SELECT id, vk_id FROM students WHERE group_code=?", (group,)).fetchall()
        db.executemany("DELETE FROM students WHERE id=?", ((row["id"],) for row in old_members if row["vk_id"] not in roster))
        db.executemany(
            """INSERT INTO students(group_code, vk_id, name) VALUES (?, ?, ?)
               ON CONFLICT(vk_id) DO UPDATE SET name=excluded.name""",
            ((group, vk_id, name) for vk_id, name in roster.items()),
        )
    print(f"Группа {group}: загружено студентов — {len(roster)}.")



if __name__ == "__main__":
    main()

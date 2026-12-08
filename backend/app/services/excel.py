from datetime import datetime
from io import BytesIO
from zoneinfo import ZoneInfo

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from app.core.config import TEACHER_NAME

MOSCOW = ZoneInfo("Europe/Moscow")


def excel_report(lesson, rows) -> bytes:
    book = Workbook()
    sheet = book.active
    group = lesson["group_code"]
    sheet.title = f"Группа {group}"
    date = datetime.fromtimestamp(lesson["starts_at"], MOSCOW).strftime("%d.%m.%Y %H:%M")
    sheet.append([f"Посещаемость группы {group}"])
    sheet.append([f"Преподаватель: {TEACHER_NAME}"])
    sheet.append([f"Занятие: {lesson['subject']}"])
    sheet.append([f"Дата: {date} (МСК)"])
    sheet.append([])
    sheet.append(["№", "ФИО", "Группа", "Статус", "Время (МСК)", "Способ"])
    methods = {"qr": "QR", "manual": "Вручную", "auto": "Автоматически"}
    status_style = {
        True: ("+", "C6EFCE", "006100"),
        False: ("−", "FFC7CE", "9C0006"),
    }
    present = 0
    for index, row in enumerate(rows, 1):
        attended = row["status"] == "present"
        present += attended
        mark, fill, font = status_style[attended]
        marked = row["marked_at"]
        sheet.append([
            index, row["name"], group, mark,
            datetime.fromtimestamp(marked, MOSCOW).strftime("%H:%M:%S") if marked else None,
            methods.get(row["source"], ""),
        ])
        # ФИО из файла импорта всегда записывается как текст, даже если начинается с '='.
        sheet.cell(sheet.max_row, 2).data_type = "s"
        status_cell = sheet.cell(sheet.max_row, 4)
        status_cell.fill = PatternFill("solid", fgColor=fill)
        status_cell.font = Font(color=font, bold=True)
        status_cell.alignment = Alignment(horizontal="center")
    end_row = sheet.max_row
    sheet.append([])
    sheet.append([f"Присутствовали: {present} · Отсутствовали: {len(rows) - present} · Всего: {len(rows)}"])
    for row_number in (1, 2, 3, 4, sheet.max_row):
        sheet.merge_cells(start_row=row_number, start_column=1, end_row=row_number, end_column=6)
    for cell in sheet[6]:
        cell.fill = PatternFill("solid", fgColor="004743")
        cell.font = Font(color="FFFFFF", bold=True)
        cell.alignment = Alignment(vertical="center")
    sheet["A1"].font = Font(color="004743", size=15, bold=True)
    sheet.row_dimensions[6].height = 22
    for letter, width in zip("ABCDEF", [7, 38, 12, 20, 18, 22]):
        sheet.column_dimensions[letter].width = width
    sheet.freeze_panes = "C7"
    sheet.auto_filter.ref = f"A6:F{end_row}"
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()

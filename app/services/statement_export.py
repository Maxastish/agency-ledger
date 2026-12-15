"""Выгрузка ведомости: CSV, Excel (.xlsx), PDF для печати и подписи (#65)."""

from __future__ import annotations

import csv
import io
import os
import pathlib

from app.models import PayrollStatement, PayrollStatementLine
from app.services import payment_register as register
from app.services.statements import FORM_LABELS, KIND_LABELS, STATUS_LABELS, statement_title, totals

COLUMNS = [
    ("№", None), ("ФИО", "full_name"), ("Форма занятости", "form"), ("Часы", "hours"), ("База", "base_amount"),
    ("Премия", "bonus_amount"), ("Депремирование", "penalty_amount"), ("Gross", "gross_amount"), ("Net", "net_amount"),
    ("Аванс", "advance_amount"), ("К выплате", "to_pay"),
]
FONTS = pathlib.Path(__file__).resolve().parent.parent / "assets" / "fonts"


def _form(line: PayrollStatementLine) -> str:
    return FORM_LABELS.get(line.employment_type, "— не задана") if line.employment_type else "— не задана"


def _hours(value) -> str:
    if value is None:
        return ""
    minutes = round(float(value) * 60)
    return f"{minutes // 60}:{minutes % 60:02d}"


def _cell(line: PayrollStatementLine, attr: str | None, idx: int):
    if attr is None:
        return idx
    if attr == "form":
        return _form(line)
    if attr == "hours":
        return _hours(line.hours)
    value = getattr(line, attr)
    return float(value) if value is not None and attr.endswith(("amount", "to_pay")) else value


def file_stem(statement: PayrollStatement) -> str:
    return f"vedomost_{statement.period.strftime('%Y-%m')}_{statement.kind}_{statement.employment_type or 'all'}"


REGISTER_HEAD = [
    "ФИО", "Отдел", "Сумма, руб.", "Юр лицо", "Источник (собственные средства (СС) / кредитные (ВКЛ))", "Факт оплаты",
    "Платформа СЗ", "Дата исполнения платежа", "Вид оплаты", "Вид сотрудничества", "Период расчета",
    "Комментарии", "Ссылка на документы",
]
REGISTER_KEYS = [
    "name", "department", "amount", "legal_entity", "source", "paid", "platform", "paid_date", "payment_type",
    "cooperation_type", "period", "comment", "docs_url",
]


def _register_cells(row: dict) -> list:
    return [row[key] for key in REGISTER_KEYS]


def _register_total(rows: list[dict]) -> float:
    return round(sum(r["amount"] for r in rows), 2)


def _register_total_llc(rows: list[dict]) -> float:
    return round(sum(r["amount"] for r in rows if r["legal_entity"] == "ООО"), 2)


def _company_name() -> str:
    return os.environ.get("COMPANY_NAME") or "AgencyLedger"


def to_csv(statement: PayrollStatement, lines: list[PayrollStatementLine], rows: list[dict], day) -> bytes:
    buffer = io.StringIO()
    buffer.write("\ufeff")  # BOM: Excel на Windows читает UTF-8 с кириллицей
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow([_company_name()])
    writer.writerow([register.register_title(day)])
    writer.writerow(REGISTER_HEAD)
    for row in rows:
        writer.writerow(["" if v is None else (v.strftime("%d.%m.%Y") if hasattr(v, "strftime") else v) for v in _register_cells(row)])
    writer.writerow(["Итого", "", _register_total(rows)])
    writer.writerow(["Общая сумма реестра ООО, руб.", "", _register_total_llc(rows)])
    return buffer.getvalue().encode("utf-8")


def to_xlsx(statement: PayrollStatement, lines: list[PayrollStatementLine], rows: list[dict], day) -> bytes:
    """Реестр платежей по шаблону бухгалтера (лист «Реестр») + лист «Расчёт» (база, премия, gross, net, аванс)."""
    from openpyxl import Workbook
    from openpyxl.formatting.rule import FormulaRule
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.worksheet.datavalidation import DataValidation

    thin = Side(style="thin")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center", vertical="center")
    wb = Workbook()
    ws = wb.active
    ws.title = "Реестр"
    ws["A1"] = _company_name()
    ws["A1"].font = Font(name="Calibri", size=15, bold=True)
    ws["A1"].alignment = center
    ws["A2"] = register.register_title(day)
    ws["A2"].font = Font(name="Calibri", size=15, bold=True)
    ws["A2"].alignment = Alignment(horizontal="left", vertical="center")
    ws["M2"] = "руб."
    ws["M2"].alignment = Alignment(horizontal="right")
    ws.row_dimensions[1].height = 20
    ws.row_dimensions[2].height = 20
    ws.row_dimensions[3].height = 75
    for col, title in enumerate(REGISTER_HEAD, 1):
        cell = ws.cell(row=3, column=col, value=title)
        cell.font = Font(name="Calibri", size=10, bold=True)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border

    first = 4
    for i, row in enumerate(rows):
        r = first + i
        for col, value in enumerate(_register_cells(row), 1):
            cell = ws.cell(row=r, column=col, value=value if value != "" else None)
            cell.font = Font(size=10)
            cell.border = border
            cell.alignment = Alignment(
                horizontal="left" if col in (1, 12, 13) else "center", vertical="center", wrap_text=col in (12, 13)
            )
        ws.cell(row=r, column=3).number_format = "#,##0.00"
        ws.cell(row=r, column=8).number_format = "DD.MM.YYYY"
        if row["docs_url"]:
            ws.cell(row=r, column=13).hyperlink = row["docs_url"]
            ws.cell(row=r, column=13).font = Font(size=10, color="0563C1", underline="single")
    last = first + len(rows) - 1
    total_row = last + 1
    total = ws.cell(row=total_row, column=3, value=f"=SUM(C{first}:C{last})" if rows else 0)
    total.font = Font(size=10, bold=True)
    total.number_format = "#,##0.00"
    total.alignment = center
    total.border = border
    ws.cell(row=total_row + 2, column=1, value="Общая сумма реестра, руб").font = Font(size=10, bold=True)
    ws.cell(row=total_row + 2, column=3, value=f"=C{total_row}")
    ws.cell(row=total_row + 3, column=1, value="Общая сумма реестра ООО, руб.").font = Font(size=10, bold=True)
    ws.cell(row=total_row + 3, column=3, value=f'=SUMIF(D{first}:D{last},"ООО",C{first}:C{last})' if rows else 0)
    for r in (total_row + 2, total_row + 3):
        ws.cell(row=r, column=3).font = Font(size=10, bold=True)
        ws.cell(row=r, column=3).number_format = "#,##0.00"
        ws.cell(row=r, column=3).alignment = center

    if rows:
        lists = (
            ("B", "-,Аутстафф,Аутсорс,БЭК"), ("D", ",".join(register.LEGAL_ENTITIES)), ("E", ",".join(register.SOURCES)),
            ("F", f"{register.PAID},{register.UNPAID}"), ("G", ",".join(register.PLATFORMS)),
            ("I", ",".join(register.PAYMENT_TYPES)), ("J", ",".join(register.COOPERATION_TYPES)),
        )
        for col, values in lists:
            validation = DataValidation(type="list", formula1='"' + values + '"', allow_blank=True)
            ws.add_data_validation(validation)
            validation.add(f"{col}{first}:{col}{last}")
        ws.conditional_formatting.add(
            f"F{first}:F{last}",
            FormulaRule(
                formula=[f'F{first}="{register.UNPAID}"'],
                fill=PatternFill(start_color="F4C7C3", end_color="F4C7C3", fill_type="solid"),
            ),
        )
    for col, width in zip("ABCDEFGHIJKLM", (22, 12, 15, 10, 18, 13, 14, 15, 12, 15, 11, 30, 32)):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "B4"

    calc = wb.create_sheet("Расчёт")
    calc.append([statement_title(statement.period, statement.kind, statement.employment_type)])
    calc["A1"].font = Font(bold=True, size=13)
    calc.append([f"Статус: {STATUS_LABELS.get(statement.status, statement.status)}"
                 + (f" · оплачена {statement.paid_date:%d.%m.%Y}" if statement.paid_date else "")])
    calc.append([])
    calc.append([name for name, _ in COLUMNS])
    for cell in calc[4]:
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal="center", wrap_text=True)
    for i, line in enumerate(lines, 1):
        calc.append([_cell(line, attr, i) for _, attr in COLUMNS])
    t = totals(lines)
    calc.append(["", "Итого", "", "", t["base"], t["bonus"], t["penalty"], t["gross"], t["net"], t["advance"], t["to_pay"]])
    for cell in calc[calc.max_row]:
        cell.font = Font(bold=True)
    for col, width in zip("ABCDEFGHIJK", (5, 34, 20, 9, 13, 13, 15, 13, 13, 13, 14)):
        calc.column_dimensions[col].width = width
    for r in calc.iter_rows(min_row=5, min_col=5, max_col=11):
        for cell in r:
            cell.number_format = "#,##0.00"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def to_pdf(statement: PayrollStatement, lines: list[PayrollStatementLine], rows: list[dict], day) -> bytes:
    """A4 альбомный: реестр в столбцах шаблона, итоги, места для подписей."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    for name, file in (("DejaVu", "DejaVuSans.ttf"), ("DejaVu-Bold", "DejaVuSans-Bold.ttf")):
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(FONTS / file)))

    title = ParagraphStyle("t", fontName="DejaVu-Bold", fontSize=13, leading=17)
    small = ParagraphStyle("s", fontName="DejaVu", fontSize=9, leading=12, textColor=colors.HexColor("#444444"))
    cell_style = ParagraphStyle("c", fontName="DejaVu", fontSize=6.5, leading=8)
    bold_style = ParagraphStyle("b", parent=cell_style, fontName="DejaVu-Bold")
    head_style = ParagraphStyle("h", fontName="DejaVu-Bold", fontSize=6.5, leading=8, alignment=1)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=10 * mm, rightMargin=10 * mm, topMargin=12 * mm,
                            bottomMargin=12 * mm, title=register.register_title(day))

    def money(v):
        return f"{float(v):,.2f}".replace(",", " ").replace(".", ",")

    def text(v):
        if v is None:
            return ""
        return v.strftime("%d.%m.%Y") if hasattr(v, "strftime") else str(v)

    data = [[Paragraph(h, head_style) for h in REGISTER_HEAD]]
    for row in rows:
        data.append([Paragraph(money(v) if isinstance(v, float) else text(v), cell_style) for v in _register_cells(row)])
    data.append([Paragraph("Итого", bold_style), "", Paragraph(money(_register_total(rows)), bold_style)] + [""] * 10)
    widths = [26, 14, 19, 12, 20, 17, 15, 18, 14, 17, 13, 36, 35]
    table = Table(data, colWidths=[w * mm for w in widths], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8e8e8")), ("GRID", (0, 0), (-1, -1), 0.3, colors.grey),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story = [
        Paragraph(_company_name(), title), Paragraph(register.register_title(day), title),
        Paragraph(f"Ведомость: {statement_title(statement.period, statement.kind, statement.employment_type)} · "
                  f"статус: {STATUS_LABELS.get(statement.status, statement.status)} · строк: {len(rows)}", small),
        Spacer(1, 4 * mm), table, Spacer(1, 4 * mm),
        Paragraph(f"Общая сумма реестра: {money(_register_total(rows))} руб. · ООО: {money(_register_total_llc(rows))} руб.", small),
        Spacer(1, 12 * mm),
        Paragraph("Утвердил: ____________________ / ____________________  дата: ____________", small),
        Spacer(1, 6 * mm),
        Paragraph("Выплату произвёл: ____________________ / ____________________  дата: ____________", small),
    ]
    doc.build(story)
    return buf.getvalue()


# ── ведомость часов ───────────────────────────────────────────────────────

def _hours_table(data: dict) -> tuple[list[str], list[list], list]:
    """(шапка, строки, итоговая строка): ФИО, часы по каждому проекту, всего."""
    keys = [p["key"] for p in data["projects"]]
    head = ["№", "ФИО"] + [p["key"] + (f" ({p['name']})" if p["name"] else "") for p in data["projects"]] + ["Всего"]
    body = []
    for i, person in enumerate(data["rows"], 1):
        body.append([i, person["full_name"]] + [_hours(person["projects"].get(k)) if person["projects"].get(k) else "" for k in keys] + [_hours(person["total_hours"])])
    foot = ["", "Итого"] + [_hours(p["total_hours"]) for p in data["projects"]] + [_hours(data["total_hours"])]
    return head, body, foot


def hours_title(data: dict) -> str:
    months = ("январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь")
    return f"Ведомость часов · {months[data['period'].month - 1]} {data['period'].year}"


def hours_file_stem(data: dict) -> str:
    return f"vedomost_chasov_{data['period'].strftime('%Y-%m')}"


def hours_csv(data: dict) -> bytes:
    head, body, foot = _hours_table(data)
    buffer = io.StringIO()
    buffer.write("\ufeff")
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow([hours_title(data)])
    writer.writerow(head)
    writer.writerows(body)
    writer.writerow(foot)
    return buffer.getvalue().encode("utf-8")


def hours_xlsx(data: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    head, body, foot = _hours_table(data)
    wb = Workbook()
    ws = wb.active
    ws.title = "Часы"
    ws.append([hours_title(data)])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append([])
    ws.append(head)
    for cell in ws[3]:
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal="center", wrap_text=True)
    for row in body:
        ws.append(row)
    ws.append(foot)
    for cell in ws[ws.max_row]:
        cell.font = Font(bold=True)
    ws.column_dimensions["A"].width = 5
    ws.column_dimensions["B"].width = 34
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


_WEEKDAYS = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")


def timesheet_title(data: dict) -> str:
    months = ("январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь")
    return f"Часы · {data['full_name']} · {months[data['period'].month - 1]} {data['period'].year}"


def timesheet_file_stem(data: dict) -> str:
    who = (data.get("email") or "").split("@")[0] or str(data["employee_id"])[:8]
    return f"chasy_{data['period'].strftime('%Y-%m')}_{who}"


def timesheet_xlsx(data: dict) -> bytes:
    """Табель сотрудника: строки — проекты, столбцы — дни месяца, на пересечении часы. Часы — время Excel
    (`[ч]:мм`, как в Jira): значение ячейки — доля суток, итоги считаются формулами."""
    from datetime import date

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    period = data["period"]
    n = data["days_in_month"]
    days = range(1, n + 1)
    weekend = {d for d in days if date(period.year, period.month, d).weekday() >= 5}
    weekend_fill = PatternFill("solid", fgColor="E8E8E8")
    head_fill = PatternFill("solid", fgColor="DDE6F3")
    total_col = 3 + n

    wb = Workbook()
    ws = wb.active
    ws.title = "Табель"
    ws.append([timesheet_title(data)])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append([])
    ws.append(["Проект", "Название"] + list(days) + ["Всего"])
    ws.append(["", ""] + [_WEEKDAYS[date(period.year, period.month, d).weekday()] for d in days] + [""])
    for row in (3, 4):
        for cell in ws[row]:
            cell.font = Font(bold=True)
            cell.fill = head_fill
            cell.alignment = Alignment(horizontal="center")
        for d in weekend:
            ws.cell(row=row, column=2 + d).fill = weekend_fill

    first_data = ws.max_row + 1
    for proj in data["projects"]:
        ws.append([proj["key"], proj["name"] or ""] + [proj["days"].get(d, 0) / 24 or None for d in days])
        r = ws.max_row
        ws.cell(row=r, column=total_col, value=f"=SUM(C{r}:{get_column_letter(total_col - 1)}{r})")
    last_data = ws.max_row
    ws.append(["Итого", ""])
    foot = ws.max_row
    for col in range(3, total_col + 1):
        letter = get_column_letter(col)
        ws.cell(row=foot, column=col, value=f"=SUM({letter}{first_data}:{letter}{last_data})")
    for row in ws.iter_rows(min_row=first_data, max_row=foot, min_col=3, max_col=total_col):
        for cell in row:
            cell.number_format = "[h]:mm"
            cell.alignment = Alignment(horizontal="center")
    for d in weekend:
        for r in range(first_data, foot + 1):
            ws.cell(row=r, column=2 + d).fill = weekend_fill
    for cell in ws[foot]:
        cell.font = Font(bold=True)
    for r in range(first_data, foot + 1):
        ws.cell(row=r, column=total_col).font = Font(bold=True)
    ws.column_dimensions["A"].width = 12
    ws.column_dimensions["B"].width = 26
    for col in range(3, total_col):
        ws.column_dimensions[get_column_letter(col)].width = 6.5
    ws.column_dimensions[get_column_letter(total_col)].width = 10
    ws.freeze_panes = ws.cell(row=5, column=3)
    _entries_sheet(wb, data)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def entries_file_stem(data: dict) -> str:
    return timesheet_file_stem(data).replace("chasy_", "zadachi_", 1)


def entries_xlsx(data: dict) -> bytes:
    """Только список «дата — задача — часы» одним листом (то, что на экране в виде «По задачам»)."""
    from openpyxl import Workbook

    wb = Workbook()
    wb.remove(wb.active)
    _entries_sheet(wb, data)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _entries_sheet(wb, data: dict) -> None:
    """Лист «По задачам»: дата — задача — название — проект — часы (по записям, с итогом)."""
    from openpyxl.styles import Alignment, Font, PatternFill

    from app.config import get_settings

    base = get_settings().jira_base_url.rstrip("/")
    ws = wb.create_sheet("По задачам")
    ws.append([timesheet_title(data)])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append([])
    ws.append(["Дата", "Задача", "Название", "Проект", "Часы"])
    for cell in ws[3]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="DDE6F3")
        cell.alignment = Alignment(horizontal="center")
    first = ws.max_row + 1
    for e in data["entries"]:
        ws.append([e["work_date"], e["issue_key"], e["issue_summary"] or "", e["project_key"], e["hours"] / 24])
        r = ws.max_row
        ws.cell(row=r, column=1).number_format = "DD.MM.YYYY"
        ws.cell(row=r, column=5).number_format = "[h]:mm"
        if base:
            ws.cell(row=r, column=2).hyperlink = f"{base}/browse/{e['issue_key']}"
            ws.cell(row=r, column=2).font = Font(color="0563C1", underline="single")
    last = ws.max_row
    ws.append(["Итого", "", "", "", f"=SUM(E{first}:E{last})" if last >= first else 0])
    for cell in ws[ws.max_row]:
        cell.font = Font(bold=True)
    ws.cell(row=ws.max_row, column=5).number_format = "[h]:mm"
    for col, width in zip("ABCDE", (12, 14, 60, 10, 10)):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A4"


def hours_pdf(data: dict) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    for name, file in (("DejaVu", "DejaVuSans.ttf"), ("DejaVu-Bold", "DejaVuSans-Bold.ttf")):
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(FONTS / file)))
    head, body, foot = _hours_table(data)
    cell_style = ParagraphStyle("c", fontName="DejaVu", fontSize=7, leading=9)
    head_cells = [Paragraph(h, ParagraphStyle("h", fontName="DejaVu-Bold", fontSize=7, leading=9)) for h in head]
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=10 * mm, rightMargin=10 * mm, topMargin=12 * mm, bottomMargin=12 * mm,
                            title=hours_title(data))
    usable = (297 - 20) * mm
    first = [9 * mm, 55 * mm]
    rest = (usable - sum(first)) / max(len(head) - 2, 1)
    table = Table([head_cells] + [[str(c) for c in row] for row in body] + [[str(c) for c in foot]],
                  colWidths=first + [rest] * (len(head) - 2), repeatRows=1)
    table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), "DejaVu"), ("FONTSIZE", (0, 0), (-1, -1), 7),
        ("FONTNAME", (0, -1), (-1, -1), "DejaVu-Bold"), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8e8e8")),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.grey), ("ALIGN", (2, 1), (-1, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    title = ParagraphStyle("t", fontName="DejaVu-Bold", fontSize=13, leading=17)
    doc.build([Paragraph(hours_title(data), title), Spacer(1, 4 * mm), table, Spacer(1, 10 * mm),
               Paragraph("Проверил: ____________________ / ____________________  дата: ____________", cell_style)])
    return buf.getvalue()

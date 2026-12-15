"""Реестр платежей: ведомость в формате шаблона «Реестр расходных операций».

Столбцы шаблона: ФИО · Отдел · Сумма · Юр лицо · Источник · Факт оплаты · Платформа СЗ · Дата исполнения ·
Вид оплаты · Вид сотрудничества · Период расчета · Комментарии · Ссылка на документы.
Часть значений выводится из данных (ФИО, отдел, сумма, оплата, период), остальное вводит бухгалтер в строке
ведомости; пустое поле = значение по умолчанию.
"""

from __future__ import annotations

import re
from datetime import date

LEGAL_ENTITIES = ("ООО", "ИП", "-")
SOURCES = ("СС", "ВКЛ")                                 # собственные средства / кредитные
PLATFORMS = ("Консоль", "-")
PAYMENT_TYPES = ("Оклад", "Бонусы", "Тестовое")
COOPERATION_TYPES = ("ГПХ (РБ)", "ГПХ (РФ)", "ТК", "ИП", "СЗ", "ФЛ")
PAID, UNPAID = "Оплачено", "Неоплачено"
WEEKDAYS = ("ПН", "ВТ", "СР", "ЧТ", "ПТ", "СБ", "ВС")

COOPERATION_BY_FORM = {"ip": "ИП", "self_employed": "СЗ", "labor_contract": "ТК", "gph": "ГПХ (РФ)"}

_CYRILLIC = re.compile(r"^[А-Яа-яЁё\-]+$")


def short_name(full_name: str) -> str:
    """«Романова Елена Ивановна» → «Романова Е.»; нераспознанное (латиница, одно слово) — как есть."""
    parts = (full_name or "").split()
    if len(parts) >= 2 and _CYRILLIC.match(parts[0]) and _CYRILLIC.match(parts[1]):
        return f"{parts[0]} {parts[1][0].upper()}."
    return (full_name or "").strip()


def department_label(department: str | None) -> str:
    """Отдел по шаблону: Аутстафф / Аутсорс / БЭК (остальные отделы) / «-» (отдел не указан)."""
    d = (department or "").strip().casefold()
    if not d:
        return "-"
    if "аутстаф" in d:
        return "Аутстафф"
    if "аутсорс" in d:
        return "Аутсорс"
    return "БЭК"


def period_label(period: date) -> str:
    """Период расчёта: месяц.год, как в шаблоне («09.26»)."""
    return f"{period.month:02d}.{period.year % 100:02d}"


def weekday_label(day: date) -> str:
    return WEEKDAYS[day.weekday()]


def register_title(day: date) -> str:
    return f"Реестр расходных операций на {day:%d.%m.%Y} ({weekday_label(day)})"


def register_row(statement, line, department: str | None) -> dict:
    """Одна строка реестра: значения, как они попадают на экран и в выгрузки."""
    paid = statement.status == "paid"
    return {
        "name": short_name(line.full_name),
        "department": department_label(department),
        "amount": float(line.to_pay or 0),
        "legal_entity": line.legal_entity or "-",
        "source": line.source or "",
        "paid": PAID if paid else UNPAID,
        "platform": line.platform or "-",
        "paid_date": statement.paid_date if paid else None,
        "payment_type": line.payment_type or "Оклад",
        "cooperation_type": line.cooperation_type or COOPERATION_BY_FORM.get(line.employment_type or "", ""),
        "period": period_label(statement.period),
        "comment": line.comment or "",
        "docs_url": line.docs_url or "",
    }

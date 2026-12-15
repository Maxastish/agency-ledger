"""
Клиент Google Sheets API (read-only) + синхронизация двух бухгалтерских
таблиц в свои snapshot-таблицы с историей (V2, "Аутстафф-выручка").

Копируем значения как есть — НЕ пересчитываем БМП/ОП/маржу, это логика
бухгалтера, за пределами задачи (см. CLAUDE.md, Roadmap V2).

Источник 1 — "Аутстафф Основная", вкладка PnL_<год>: строки сгруппированы
блоками по месяцам (строка-разделитель вида "Август (168 ч.)" перед блоком).
Источник 2 — "Бюджет Аутсорса", вкладка PnL: физически хранит только
ТЕКУЩИЙ месяц (заголовок блока вида "АВГУСТ_26") — вкладка переиспользуется
бухгалтером из месяца в месяц, поэтому наша копия — единственное место, где
сохраняется история прошлых периодов.

Стратегия синхронизации — SCD-2, единая для обеих таблиц (см. app/models.py:
OutstaffPnlSnapshot, OutsourceBudgetSnapshot):
  - натуральный ключ встретился, значения не изменились -> обновляем только
    last_seen_at у текущей (valid_to IS NULL) строки — не плодим версии на
    почти неизменных данных;
  - встретился, значения изменились -> закрываем старую версию (valid_to =
    now), вставляем новую;
  - натуральный ключ принадлежит периоду, который в этом прогоне
    присутствовал на листе, но сам не встретился -> строку удалили на листе,
    закрываем как пропавшую;
  - натуральный ключ принадлежит периоду, которого в этом прогоне на листе
    вообще не было (типичный случай для источника 2, где виден только
    текущий месяц) -> не трогаем, это архив прошлого периода.

Ячейки с ошибками (#REF!, #N/A, ...) — а в источнике 2 это известная
бухгалтерам проблема в колонке "Факт доход (согласовано с заказчиком)" —
сохраняются как None + запись в parse_warnings. Значение никогда не
подменяется выдуманным числом.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from urllib.parse import quote

import httpx
from loguru import logger
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.database import AsyncSessionLocal
from app.models import CompanyPnlSnapshot, OutstaffPnlSnapshot, OutsourceBudgetSnapshot, ServiceBudgetSnapshot

SHEETS_SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly"]

RU_MONTHS = {
    "январь": 1, "февраль": 2, "март": 3, "апрель": 4, "май": 5, "июнь": 6,
    "июль": 7, "август": 8, "сентябрь": 9, "октябрь": 10, "ноябрь": 11, "декабрь": 12,
}
RU_MONTHS_BY_NUMBER = {number: name.capitalize() for name, number in RU_MONTHS.items()}

ERROR_TOKENS = {"#REF!", "#N/A", "#DIV/0!", "#VALUE!", "#NAME?", "#NULL!", "#NUM!", "#ERROR!"}

# заголовок->алиасы. Сверяется с реальной первой строкой вкладки при каждом
# прогоне — колонки в проде могут сдвинуться относительно того, что было
# снято при осмотре таблиц вручную.
#
# Источник 1 имеет двухстрочную шапку: одиночные поля (этот словарь) — в
# верхней строке, плюс три параллельных блока БМП/ОП/Факт (группа в верхней
# строке + подпись Часы/Доход без НДС/ДОП Затраты/Расход/Маржа/Маржинальность
# в нижней — см. _match_outstaff_header, GROUP_ALIASES, SUBFIELD_ALIASES).
OUTSTAFF_SINGLE_ROW_ALIASES = {
    "specialist_name": ["специалист"],
    "manager_name": ["менеджер"],
    "month_label": ["месяц"],
    "project": ["проект"],
    "client_name": ["заказчик"],
    "stack": ["стек"],
    "purchase_rate": ["покупка без ндс"],
    "sale_rate": ["продажа без ндс"],
}

GROUP_ALIASES = {"бмп": "bmp", "оп": "op", "факт": "fact"}
SUBFIELD_ALIASES = {
    "часы": "hours",
    "доход без ндс": "revenue",
    "доп затраты": "extra_costs",
    "расход": "expense",
    "маржа": "margin",
    "маржинальность": "margin_pct",
}

BUDGET_HEADER_ALIASES = {
    "work_name": ["согласованные работы"],
    "date_start": ["дата начала"],
    "date_end": ["дата конца"],
    "client_name": ["клиент"],
    "bmp_income": ["бмп доход"],
    "bmp_expense": ["бмп расход"],
    "op_income": ["оп доход"],
    "op_expense": ["оп расход"],
    "fact_income": ["факт доход"],
    "fact_expense": ["факт расход"],
    "fact_income_agreed": ["факт доход (согласовано с заказчиком)", "факт доход согласовано с заказчиком"],
    "bmp_margin": ["бмп маржа"],
    "bmp_margin_pct": ["бмп маржинальность"],
    "op_margin": ["оп маржа"],
    "op_margin_pct": ["оп маржинальность"],
    "fact_margin": ["факт маржа"],
    "fact_margin_pct": ["факт маржинальность"],
}


# "Бюджет сервисов" — один лист на месяц, вкладка вида "Октябрь 2026" (см.
# parse_services_budget). Заголовки сверяются с реальной первой строкой при
# каждом прогоне, а не зашиваются по номеру колонки.
SERVICES_BUDGET_ALIASES = {
    "service_name": ["сервис"],
    "description": ["описание сервиса", "описание"],
    "due_date": ["дата оплаты"],
    "currency": ["валюта"],
    "unit_price": ["цена за единицу"],
    "quantity": ["кол-во", "количество"],
    "amount_rub": ["сумма в рублях"],
    "fx_rate": ["курс"],
    "amount_to_pay": ["сумма к оплате"],
    "payment_source": ["источник оплаты"],
    "payment_status": ["статус оплаты"],
}


def _normalize_header(value) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().lower()


def _header_matches(cell: str, aliases) -> bool:
    """Заголовок совпал с алиасом точно либо с пояснением в скобках
    ("Дата оплаты (срок)" -> "дата оплаты")."""
    return cell in aliases or any(cell.startswith(f"{a} (") for a in aliases)


def _match_header_row(rows: list[list], aliases: dict[str, list[str]]) -> tuple[int, dict[str, int]] | None:
    """Ищет строку заголовков — первую строку, где нашлась колонка с самым
    "якорным" алиасом (первый ключ словаря aliases). Возвращает (номер
    строки, {поле: индекс_колонки})."""
    anchor_field = next(iter(aliases))
    anchor_aliases = {a for a in aliases[anchor_field]}

    for row_idx, row in enumerate(rows):
        normalized = [_normalize_header(cell) for cell in row]
        if not any(_header_matches(cell, anchor_aliases) for cell in normalized):
            continue

        columns: dict[str, int] = {}
        for field_name, field_aliases in aliases.items():
            for col_idx, cell in enumerate(normalized):
                if _header_matches(cell, field_aliases):
                    columns[field_name] = col_idx
                    break
        return row_idx, columns
    return None


def _match_outstaff_header(rows: list[list]) -> tuple[int, dict[str, int]] | None:
    """Источник 1 — двухстрочная шапка. Верхняя строка: одиночные поля
    (Специалист, Менеджер, ...) + групповые заголовки БМП/ОП/Факт (мёрж-
    ячейки — Sheets API отдаёт текст только в первой колонке группы, дальше
    пустые ячейки до конца группы). Нижняя строка: подписи внутри каждой
    группы (Часы, Доход без НДС, ДОП Затраты, Расход, Маржа, Маржинальность)
    — одни и те же подписи повторяются в каждой группе, поэтому колонка
    определяется парой (группа сверху, подпись снизу: "bmp_hours",
    "op_revenue", "fact_margin_pct" и т.д.), а не только подписью снизу.
    Возвращает (индекс строки ПЕРЕД первой строкой данных, {поле: колонка})."""
    anchor_aliases = set(OUTSTAFF_SINGLE_ROW_ALIASES["specialist_name"])

    for row_idx, row in enumerate(rows[:-1]):
        normalized = [_normalize_header(cell) for cell in row]
        if not any(cell in anchor_aliases for cell in normalized):
            continue

        columns: dict[str, int] = {}
        for field_name, field_aliases in OUTSTAFF_SINGLE_ROW_ALIASES.items():
            for col_idx, cell in enumerate(normalized):
                if cell in field_aliases:
                    columns[field_name] = col_idx
                    break

        sub_row = rows[row_idx + 1]
        sub_normalized = [_normalize_header(cell) for cell in sub_row]
        current_group: str | None = None
        for col_idx in range(max(len(normalized), len(sub_normalized))):
            top_cell = normalized[col_idx] if col_idx < len(normalized) else ""
            if top_cell in GROUP_ALIASES:
                current_group = GROUP_ALIASES[top_cell]
            sub_cell = sub_normalized[col_idx] if col_idx < len(sub_normalized) else ""
            if current_group and sub_cell in SUBFIELD_ALIASES:
                columns[f"{current_group}_{SUBFIELD_ALIASES[sub_cell]}"] = col_idx

        return row_idx + 1, columns  # +1: под шапкой ещё строка подписей, данные начинаются дальше
    return None


def _cell(row: list, col_idx: int | None):
    if col_idx is None or col_idx >= len(row):
        return None
    value = row[col_idx]
    return value if value != "" else None


def _parse_number(raw, warnings: list[dict], column: str) -> float | None:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    text_value = str(raw).strip()
    if not text_value:
        return None
    if text_value in ERROR_TOKENS or text_value.startswith("#"):
        warnings.append({"column": column, "raw_value": text_value})
        return None
    try:
        return float(text_value.replace(" ", "").replace(",", "."))
    except ValueError:
        warnings.append({"column": column, "raw_value": text_value})
        return None


def _parse_date(raw, warnings: list[dict], column: str) -> date | None:
    if raw is None:
        return None
    text_value = str(raw).strip()
    if not text_value:
        return None
    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d.%m.%y"):
        try:
            return datetime.strptime(text_value, fmt).date()
        except ValueError:
            continue
    warnings.append({"column": column, "raw_value": text_value})
    return None


def _services_tab_period(tab_name: str) -> date | None:
    """Вкладка "Бюджета сервисов" — "<Месяц> <Год>" ("Октябрь 2026"); период
    берётся из имени целиком. Любое другое имя — не месячная вкладка (None)."""
    m = re.fullmatch(r"\s*([а-яё]+)\s+(\d{4})\s*", tab_name.lower())
    if not m or m.group(1) not in RU_MONTHS:
        return None
    return date(int(m.group(2)), RU_MONTHS[m.group(1)], 1)


@dataclass
class ParsedRow:
    natural_key: tuple
    period: date
    values: dict
    parse_warnings: list[dict] = field(default_factory=list)
    source_row_number: int = 0


def parse_outstaff_pnl(rows: list[list], year: int, source_tab: str) -> list[ParsedRow]:
    """Парсит вкладку PnL_<год> источника "Аутстафф Основная"."""
    header = _match_outstaff_header(rows)
    if header is None:
        logger.error("sheets_client: не найдена строка заголовков в {}", source_tab)
        return []
    header_row_idx, columns = header

    parsed: list[ParsedRow] = []
    current_month: int | None = None  # из строки-разделителя ("Август (168 ч.)" / "ОКТЯБРЬ")

    def _month_from(value) -> int | None:
        m = re.match(r"^([а-яё]+)", _normalize_header(value))
        return RU_MONTHS.get(m.group(1)) if m else None

    for row_idx, row in enumerate(rows[header_row_idx + 1 :], start=header_row_idx + 2):
        if not any(_cell(row, i) is not None for i in range(len(row))):
            continue

        first_cell = _normalize_header(_cell(row, 0))
        if not first_cell:
            continue

        # строка-разделитель месяца: колонка A — только название месяца
        # (возможно с "(168 ч.)"), без данных специалиста. Формат отличается
        # между вкладками (PnL_2026: "Август (168 ч.)", PnL_2025: "ОКТЯБРЬ").
        divider_match = re.match(r"^([а-яё]+)(\s*\(.*)?$", first_cell)
        if divider_match and divider_match.group(1) in RU_MONTHS:
            current_month = RU_MONTHS[divider_match.group(1)]
            continue

        if first_cell.startswith("итого"):
            continue

        specialist_name = _cell(row, columns.get("specialist_name"))
        if specialist_name is None:
            continue

        # период: сначала из построчной колонки "Месяц" (есть на обеих
        # вкладках), иначе — из последнего разделителя.
        effective_month = _month_from(_cell(row, columns.get("month_label"))) or current_month
        if effective_month is None:
            logger.warning(
                "sheets_client: строка {} в {} без определённого месяца, пропущена", row_idx, source_tab
            )
            continue

        warnings: list[dict] = []
        period = date(year, effective_month, 1)
        project = _cell(row, columns.get("project")) or ""
        stack = _cell(row, columns.get("stack")) or ""

        values = {
            "manager_name": _cell(row, columns.get("manager_name")),
            "client_name": _cell(row, columns.get("client_name")),
            "purchase_rate": _parse_number(_cell(row, columns.get("purchase_rate")), warnings, "Покупка без НДС"),
            "sale_rate": _parse_number(_cell(row, columns.get("sale_rate")), warnings, "Продажа без НДС"),
            "source_tab": source_tab,
        }
        for prefix, label in (("bmp", "БМП"), ("op", "ОП"), ("fact", "Факт")):
            values[f"{prefix}_hours"] = _parse_number(
                _cell(row, columns.get(f"{prefix}_hours")), warnings, f"{label}: Часы"
            )
            values[f"{prefix}_revenue"] = _parse_number(
                _cell(row, columns.get(f"{prefix}_revenue")), warnings, f"{label}: Доход без НДС"
            )
            values[f"{prefix}_extra_costs"] = _parse_number(
                _cell(row, columns.get(f"{prefix}_extra_costs")), warnings, f"{label}: ДОП Затраты"
            )
            values[f"{prefix}_expense"] = _parse_number(
                _cell(row, columns.get(f"{prefix}_expense")), warnings, f"{label}: Расход"
            )
            values[f"{prefix}_margin"] = _parse_number(
                _cell(row, columns.get(f"{prefix}_margin")), warnings, f"{label}: Маржа"
            )
            values[f"{prefix}_margin_pct"] = _parse_number(
                _cell(row, columns.get(f"{prefix}_margin_pct")), warnings, f"{label}: Маржинальность"
            )

        parsed.append(
            ParsedRow(
                natural_key=(period, specialist_name, project, stack),
                period=period,
                values=values,
                parse_warnings=warnings,
                source_row_number=row_idx,
            )
        )

    return parsed


def parse_outsource_budget(rows: list[list]) -> list[ParsedRow]:
    """Парсит вкладку PnL источника "Бюджет Аутсорса" — виден только
    текущий месяц, заголовок блока вида "АВГУСТ_26"."""
    header = _match_header_row(rows, BUDGET_HEADER_ALIASES)
    if header is None:
        logger.error("sheets_client: не найдена строка заголовков в PnL (Бюджет Аутсорса)")
        return []
    header_row_idx, columns = header

    parsed: list[ParsedRow] = []
    current_period: date | None = None

    for row_idx, row in enumerate(rows[header_row_idx + 1 :], start=header_row_idx + 2):
        if not any(_cell(row, i) is not None for i in range(len(row))):
            continue

        first_cell = _normalize_header(_cell(row, 0))
        month_match = re.match(r"^([а-яё]+)_(\d{2})$", first_cell)
        is_month_header_row = bool(month_match and month_match.group(1) in RU_MONTHS)
        if is_month_header_row:
            # Заголовок месяца делит строку с данными первого клиента блока
            # (см. реальную структуру листа) — не пропускаем строку целиком,
            # только запоминаем период и идём проверять остальные колонки.
            current_period = date(2000 + int(month_match.group(2)), RU_MONTHS[month_match.group(1)], 1)
        elif first_cell.startswith("итого") or first_cell.startswith("пмф") or first_cell.startswith("подрядчики"):
            continue

        client_name = _cell(row, columns.get("client_name"))
        # На строке с меткой месяца колонка "Согласованные работы" физически
        # занята текстом метки (см. is_month_header_row выше) — не путать
        # его с реальным именем работы.
        work_name = "" if is_month_header_row and columns.get("work_name") == 0 else (_cell(row, columns.get("work_name")) or "")
        if client_name is None:
            continue

        if current_period is None:
            logger.warning(
                "sheets_client: строка {} в PnL (Бюджет Аутсорса) без определённого месяца, пропущена",
                row_idx,
            )
            continue

        warnings: list[dict] = []
        values = {
            "date_start": _parse_date(_cell(row, columns.get("date_start")), warnings, "Дата начала"),
            "date_end": _parse_date(_cell(row, columns.get("date_end")), warnings, "Дата конца"),
            "bmp_income": _parse_number(_cell(row, columns.get("bmp_income")), warnings, "БМП Доход"),
            "bmp_expense": _parse_number(_cell(row, columns.get("bmp_expense")), warnings, "БМП Расход"),
            "op_income": _parse_number(_cell(row, columns.get("op_income")), warnings, "ОП доход"),
            "op_expense": _parse_number(_cell(row, columns.get("op_expense")), warnings, "ОП расход"),
            "fact_income": _parse_number(_cell(row, columns.get("fact_income")), warnings, "Факт доход"),
            "fact_expense": _parse_number(_cell(row, columns.get("fact_expense")), warnings, "Факт расход"),
            "fact_income_agreed": _parse_number(
                _cell(row, columns.get("fact_income_agreed")), warnings, "Факт доход (согласовано с заказчиком)"
            ),
            "bmp_margin": _parse_number(_cell(row, columns.get("bmp_margin")), warnings, "БМП маржа"),
            "bmp_margin_pct": _parse_number(_cell(row, columns.get("bmp_margin_pct")), warnings, "БМП маржинальность"),
            "op_margin": _parse_number(_cell(row, columns.get("op_margin")), warnings, "ОП маржа"),
            "op_margin_pct": _parse_number(_cell(row, columns.get("op_margin_pct")), warnings, "ОП маржинальность"),
            "fact_margin": _parse_number(_cell(row, columns.get("fact_margin")), warnings, "Факт маржа"),
            "fact_margin_pct": _parse_number(_cell(row, columns.get("fact_margin_pct")), warnings, "Факт маржинальность"),
        }

        parsed.append(
            ParsedRow(
                natural_key=(current_period, client_name, work_name),
                period=current_period,
                values=values,
                parse_warnings=warnings,
                source_row_number=row_idx,
            )
        )

    return parsed


def current_company_pnl_tab(today: date | None = None) -> str:
    """"PNL тест" — один месяц = одна вкладка вида "Август_26", старые не
    удаляются (тот же принцип, что задумывался для "Бюджет сервисов", но
    здесь источник подтверждён реальным — см. CLAUDE.md). Имя текущей
    вкладки вычисляется, а не хранится в .env — не нужно ежемесячное ручное
    обслуживание."""
    d = today or date.today()
    return f"{RU_MONTHS_BY_NUMBER[d.month]}_{d.year % 100:02d}"


RU_MONTHS_ABBR = {
    "янв": 1, "фев": 2, "мар": 3, "апр": 4, "май": 5, "июн": 6,
    "июл": 7, "авг": 8, "сен": 9, "окт": 10, "ноя": 11, "дек": 12,
}

# Правый блок листа не подписан названием секции в источнике вообще (одним
# списком метрик до "ЧП") — это наша собственная метка структуры для
# natural_key/section, не выдуманное значение метрики (значения — те же, что
# в источнике, см. parse_company_pnl).
COMPANY_PNL_SUMMARY_SECTION = "Компания (справка)"


def _parse_period_from_company_pnl_tab(tab: str) -> date | None:
    m = re.match(r"^([А-Яа-яё]+)_(\d{2})$", tab.strip())
    if not m:
        return None
    month = RU_MONTHS.get(m.group(1).lower())
    if not month:
        return None
    return date(2000 + int(m.group(2)), month, 1)


def _parse_summary_block_period(label) -> date | None:
    """Правый блок листа подписан сокращённым месяцем вида "дек.-25" — свой
    формат, отличный и от полного "<месяц> <год>" (RU_MONTHS), и от
    "<месяц>_<гг>" в имени вкладки (_parse_period_from_company_pnl_tab)."""
    m = re.match(r"^([а-яё]{3})\.?-\s*(\d{2})$", _normalize_header(label))
    if not m or m.group(1) not in RU_MONTHS_ABBR:
        return None
    return date(2000 + int(m.group(2)), RU_MONTHS_ABBR[m.group(1)], 1)


def parse_company_pnl(rows: list[list], period: date, source_tab: str) -> list[ParsedRow]:
    """Парсит компактный P&L-дашборд компании (вкладка вида "Август_26" в
    "PNL тест") — не построчная таблица по специалисту/клиенту, а список
    секций (Аутстафф / Проектная деятельность / Накладные компании и т.д.),
    в каждой — строки-метрики (Доход, Прямые расходы, ...) с колонками
    БМП(C)/ОПП(D)/Факт(E). Строка без значения в БМП, но с текстом в
    колонке B — заголовок секции (жирный текст в источнике), не метрика.

    Не переносится: колонки "Дельта" (Руб/%, F-G) — сознательно вне задачи.

    Правый блок листа (K-N, итог до "ЧП") — отдельная справочная таблица за
    ДРУГОЙ период, не за месяц вкладки (подтверждено вживую 23.09.2026: в
    шапке K2 — "дек.-25" у вкладки "Август_26"). Период берётся из K2, не из
    имени вкладки; если формат метки не распознан — блок пропускается с
    warning в лог, а не привязывается к period вкладки (это было бы неверно
    и потенциально задвоило бы данные под чужим периодом). Секций в этом
    блоке в источнике нет — используется своя метка COMPANY_PNL_SUMMARY_SECTION.

    Строки 1-2 листа — служебные (баннер "ПЕРЕД ЗАПОЛНЕНИЕМ..." и шапка
    "Август_26 / БМП / ОПП / Факт"), данные — с 3-й."""
    parsed: list[ParsedRow] = []
    current_section: str | None = None

    for row_idx, row in enumerate(rows[2:], start=3):
        label = _cell(row, 1)  # колонка B
        if label is None:
            continue
        label = str(label).strip()
        if not label:
            continue

        bmp_raw = _cell(row, 2)  # колонка C
        if bmp_raw is None:
            # заголовок секции — нет значения БМП у самой секции, только у метрик внутри
            current_section = label
            continue

        if current_section is None:
            logger.warning(
                "sheets_client: строка {} в {} без определённой секции, пропущена", row_idx, source_tab
            )
            continue

        warnings: list[dict] = []
        values = {
            "bmp": _parse_number(bmp_raw, warnings, "БМП"),
            "opp": _parse_number(_cell(row, 3), warnings, "ОПП"),
            "fact": _parse_number(_cell(row, 4), warnings, "Факт"),
            "source_tab": source_tab,
        }

        parsed.append(
            ParsedRow(
                natural_key=(period, current_section, label),
                period=period,
                values=values,
                parse_warnings=warnings,
                source_row_number=row_idx,
            )
        )

    # Правый блок — своя таблица за свой период (K2), см. docstring выше.
    summary_label = _cell(rows[1], 10) if len(rows) > 1 else None  # K2
    summary_period = _parse_summary_block_period(summary_label) if summary_label else None
    if summary_label and summary_period is None:
        logger.warning(
            "sheets_client: правый блок в {} с меткой периода {!r} не распознан, пропущен",
            source_tab, summary_label,
        )
    elif summary_period is not None:
        for row_idx, row in enumerate(rows[2:], start=3):
            label = _cell(row, 10)  # колонка K
            if label is None:
                continue
            label = str(label).strip()
            if not label:
                continue

            bmp_raw = _cell(row, 11)  # колонка L
            if bmp_raw is None:
                continue

            warnings = []
            values = {
                "bmp": _parse_number(bmp_raw, warnings, "БМП"),
                "opp": _parse_number(_cell(row, 12), warnings, "ОПП"),
                "fact": _parse_number(_cell(row, 13), warnings, "Факт"),
                "source_tab": source_tab,
            }
            parsed.append(
                ParsedRow(
                    natural_key=(summary_period, COMPANY_PNL_SUMMARY_SECTION, label),
                    period=summary_period,
                    values=values,
                    parse_warnings=warnings,
                    source_row_number=row_idx,
                )
            )

    return parsed


def parse_services_budget(rows: list[list], source_tab: str) -> list[ParsedRow]:
    """Один лист-месяц "Бюджета сервисов" — период один на весь лист."""
    period = _services_tab_period(source_tab)
    if period is None:
        raise ValueError(f"Не удалось определить период из имени вкладки {source_tab!r}")
    header = _match_header_row(rows, SERVICES_BUDGET_ALIASES)
    if header is None:
        logger.error("sheets_client: не найдена строка заголовков в {} (Бюджет сервисов)", source_tab)
        return []
    header_row_idx, columns = header

    parsed: list[ParsedRow] = []
    for row_idx, row in enumerate(rows[header_row_idx + 1 :], start=header_row_idx + 2):
        # Итоговые строки ("Итого:", "Итого для ИП") не заполняют колонку
        # "Сервис" — отсеиваются здесь же, как и пустые строки.
        service_name = _cell(row, columns.get("service_name"))
        if service_name is None:
            continue

        warnings: list[dict] = []
        description = _cell(row, columns.get("description"))
        values = {
            "due_date": _parse_date(_cell(row, columns.get("due_date")), warnings, "Дата оплаты"),
            "currency": _cell(row, columns.get("currency")),
            "unit_price": _parse_number(_cell(row, columns.get("unit_price")), warnings, "Цена за единицу"),
            "quantity": _parse_number(_cell(row, columns.get("quantity")), warnings, "Кол-во"),
            "amount_rub": _parse_number(_cell(row, columns.get("amount_rub")), warnings, "Сумма в рублях"),
            "fx_rate": _parse_number(_cell(row, columns.get("fx_rate")), warnings, "Курс"),
            "amount_to_pay": _parse_number(_cell(row, columns.get("amount_to_pay")), warnings, "Сумма к оплате"),
            "payment_source": _cell(row, columns.get("payment_source")),
            # пусто, пока бухгалтер не отметил оплату — остаётся None, "не
            # оплачено" мы не подставляем: такого текста в таблице нет
            "payment_status": _cell(row, columns.get("payment_status")),
        }
        parsed.append(
            ParsedRow(
                natural_key=(period, str(service_name), description),
                period=period,
                values=values,
                parse_warnings=warnings,
                source_row_number=row_idx,
            )
        )
    return parsed


def _content_hash(values: dict, parse_warnings: list[dict]) -> str:
    canonical = json.dumps({"values": values, "warnings": parse_warnings}, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


NATURAL_KEY_FIELDS = {
    OutstaffPnlSnapshot: ("specialist_name", "project", "stack"),
    OutsourceBudgetSnapshot: ("client_name", "work_name"),
    ServiceBudgetSnapshot: ("service_name", "description"),
    CompanyPnlSnapshot: ("section", "metric_label"),
}


def _assign_dedup_seq(parsed_rows: list[ParsedRow]) -> list[tuple[ParsedRow, int]]:
    """Присваивает dedup_seq строкам с одинаковым натуральным ключом внутри
    одного прогона (0, 1, 2, ...) — тай-брейкер, устойчивый к сдвигу номеров
    строк на листе, см. docstring модуля."""
    seen: dict[tuple, int] = {}
    result = []
    for row in parsed_rows:
        seq = seen.get(row.natural_key, 0)
        seen[row.natural_key] = seq + 1
        result.append((row, seq))
    return result


class GoogleSheetsClient:
    def __init__(self, service_account_json_b64: str):
        info = json.loads(base64.b64decode(service_account_json_b64))
        from google.oauth2 import service_account

        self._credentials = service_account.Credentials.from_service_account_info(info, scopes=SHEETS_SCOPES)
        self._client = httpx.AsyncClient(base_url="https://sheets.googleapis.com", timeout=30.0)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _access_token(self) -> str:
        from google.auth.transport.requests import Request as GoogleAuthRequest

        if not self._credentials.valid:
            await asyncio.to_thread(self._credentials.refresh, GoogleAuthRequest())
        return self._credentials.token

    async def list_tabs(self, spreadsheet_id: str) -> list[dict]:
        """Вкладки файла: [{"title", "gid"}] — gid нужен для прямых ссылок вида #gid=..."""
        token = await self._access_token()
        resp = await self._client.get(
            f"/v4/spreadsheets/{spreadsheet_id}",
            params={"fields": "sheets.properties(title,sheetId)"},
            headers={"Authorization": f"Bearer {token}"},
        )
        resp.raise_for_status()
        return [
            {"title": sheet["properties"]["title"], "gid": sheet["properties"]["sheetId"]}
            for sheet in resp.json().get("sheets", [])
        ]

    async def list_tab_titles(self, spreadsheet_id: str) -> list[str]:
        return [tab["title"] for tab in await self.list_tabs(spreadsheet_id)]

    async def get_values(self, spreadsheet_id: str, tab_name: str) -> list[list]:
        token = await self._access_token()
        range_path = quote(f"'{tab_name}'", safe="")
        resp = await self._client.get(
            f"/v4/spreadsheets/{spreadsheet_id}/values/{range_path}",
            params={"valueRenderOption": "UNFORMATTED_VALUE", "dateTimeRenderOption": "FORMATTED_STRING"},
            headers={"Authorization": f"Bearer {token}"},
        )
        resp.raise_for_status()
        return resp.json().get("values", [])

    async def get_display_values(self, spreadsheet_id: str, tab_name: str) -> list[list]:
        """Значения так, как их видно в таблице («1 234,50 ₽», даты) — для просмотра
        вкладки на сайте. Для синка не годится: парсерам нужны сырые числа."""
        token = await self._access_token()
        range_path = quote(f"'{tab_name}'", safe="")
        resp = await self._client.get(
            f"/v4/spreadsheets/{spreadsheet_id}/values/{range_path}",
            params={"valueRenderOption": "FORMATTED_VALUE"},
            headers={"Authorization": f"Bearer {token}"},
        )
        resp.raise_for_status()
        return resp.json().get("values", [])


async def _sync_snapshot_table(
    db: AsyncSession,
    model,
    parsed_rows: list[ParsedRow],
) -> dict:
    now = datetime.utcnow()
    touched_periods = {row.period for row in parsed_rows}
    key_fields = NATURAL_KEY_FIELDS[model]

    result = await db.execute(select(model).where(model.valid_to.is_(None)))
    current_by_key: dict[tuple, object] = {
        (existing.period, *(getattr(existing, f) for f in key_fields), existing.dedup_seq): existing
        for existing in result.scalars().all()
    }

    seen_keys: set[tuple] = set()
    created = updated = unchanged = closed = 0

    for parsed, seq in _assign_dedup_seq(parsed_rows):
        key = (parsed.period, *parsed.natural_key[1:], seq)
        seen_keys.add(key)
        content_hash = _content_hash(parsed.values, parsed.parse_warnings)
        existing = current_by_key.get(key)
        natural_key_kwargs = dict(zip(key_fields, parsed.natural_key[1:]))

        if existing is not None and existing.content_hash == content_hash:
            existing.last_seen_at = now
            unchanged += 1
            continue

        if existing is not None:
            existing.valid_to = now
            updated += 1
        else:
            created += 1

        db.add(
            model(
                period=parsed.period,
                dedup_seq=seq,
                source_row_number=parsed.source_row_number,
                parse_warnings=parsed.parse_warnings or None,
                content_hash=content_hash,
                valid_from=now,
                valid_to=None,
                last_seen_at=now,
                created_at=now,
                **natural_key_kwargs,
                **parsed.values,
            )
        )

    for key, existing in current_by_key.items():
        if key in seen_keys:
            continue
        if existing.period not in touched_periods:
            continue
        existing.valid_to = now
        closed += 1

    return {"created": created, "updated": updated, "unchanged": unchanged, "closed": closed}


async def sync_outstaff_pnl(tab_name: str | None = None) -> dict:
    settings = get_settings()
    if not settings.google_sheets_service_account_json_b64:
        logger.warning("sheets_client: GOOGLE_SHEETS_SERVICE_ACCOUNT_JSON_B64 не задан, синхронизация пропущена")
        return {"skipped": True}

    tab = tab_name or settings.google_outstaff_pnl_tab
    year_match = re.search(r"(\d{4})", tab)
    if not year_match:
        raise ValueError(f"Не удалось определить год из имени вкладки {tab!r}")
    year = int(year_match.group(1))

    client = GoogleSheetsClient(settings.google_sheets_service_account_json_b64)
    try:
        rows = await client.get_values(settings.google_outstaff_spreadsheet_id, tab)
    finally:
        await client.aclose()

    parsed = parse_outstaff_pnl(rows, year, tab)
    async with AsyncSessionLocal() as db:
        stats = await _sync_snapshot_table(db, OutstaffPnlSnapshot, parsed)
        await db.commit()
    logger.info("sheets_client: outstaff_pnl ({}) синхронизирован — {}", tab, stats)
    return stats


async def sync_outsource_budget() -> dict:
    settings = get_settings()
    if not settings.google_sheets_service_account_json_b64:
        logger.warning("sheets_client: GOOGLE_SHEETS_SERVICE_ACCOUNT_JSON_B64 не задан, синхронизация пропущена")
        return {"skipped": True}

    client = GoogleSheetsClient(settings.google_sheets_service_account_json_b64)
    try:
        rows = await client.get_values(
            settings.google_outsource_budget_spreadsheet_id, settings.google_outsource_budget_tab
        )
    finally:
        await client.aclose()

    parsed = parse_outsource_budget(rows)
    async with AsyncSessionLocal() as db:
        stats = await _sync_snapshot_table(db, OutsourceBudgetSnapshot, parsed)
        await db.commit()
    logger.info("sheets_client: outsource_budget синхронизирован — {}", stats)
    return stats


async def sync_company_pnl(tab_name: str | None = None) -> dict:
    settings = get_settings()
    if not settings.google_sheets_service_account_json_b64:
        logger.warning("sheets_client: GOOGLE_SHEETS_SERVICE_ACCOUNT_JSON_B64 не задан, синхронизация пропущена")
        return {"skipped": True}

    tab = tab_name or current_company_pnl_tab()
    period = _parse_period_from_company_pnl_tab(tab)
    if period is None:
        raise ValueError(f"Не удалось определить период из имени вкладки {tab!r}")

    client = GoogleSheetsClient(settings.google_sheets_service_account_json_b64)
    try:
        rows = await client.get_values(settings.google_company_pnl_spreadsheet_id, tab)
    finally:
        await client.aclose()

    parsed = parse_company_pnl(rows, period, tab)
    async with AsyncSessionLocal() as db:
        stats = await _sync_snapshot_table(db, CompanyPnlSnapshot, parsed)
        await db.commit()
    logger.info("sheets_client: company_pnl ({}) синхронизирован — {}", tab, stats)
    return stats


class SyncUserError(Exception):
    """Ошибка с уже готовым человеческим текстом — показывается как есть."""


async def sync_company_pnl_year(year: int) -> dict:
    """Синкает все месячные вкладки P&L компании за год (имя вида
    "Август_26") — найденные по списку вкладок файла, а не по календарю: так
    не нужно знать заранее, какие месяцы бухгалтер уже завёл. Вкладки с
    нераспознанным именем (например "Октябрь (new)") пропускаются.

    Правый блок каждой вкладки — справка за ДРУГОЙ период (см.
    parse_company_pnl); если несколько вкладок указывают на один и тот же
    период справки, берём последнюю вкладку, иначе строки задвоятся.
    Каждая вкладка читается отдельно — упавшая не мешает остальным."""
    settings = get_settings()
    if not settings.google_sheets_service_account_json_b64:
        return {"skipped": True}

    client = GoogleSheetsClient(settings.google_sheets_service_account_json_b64)
    tab_rows: dict[str, list[list]] = {}
    errors: dict[str, str] = {}
    try:
        titles = await client.list_tab_titles(settings.google_company_pnl_spreadsheet_id)
        tabs = sorted(
            (t for t in titles if (p := _parse_period_from_company_pnl_tab(t)) and p.year == year),
            key=lambda t: _parse_period_from_company_pnl_tab(t),
        )
        if not tabs:
            raise SyncUserError(
                f"В файле нет вкладок за {year} год вида «Месяц_{year % 100:02d}» (например «Август_{year % 100:02d}»)."
            )
        for tab in tabs:
            try:
                tab_rows[tab] = await client.get_values(settings.google_company_pnl_spreadsheet_id, tab)
            except Exception as exc:
                logger.exception("sheets_client: вкладка {} не прочитана", tab)
                errors[tab] = explain_sync_error(exc, tab)
    finally:
        await client.aclose()

    main_rows: list[ParsedRow] = []
    summary_by_period: dict[date, tuple[int, list[ParsedRow]]] = {}
    for order, (tab, rows) in enumerate(tab_rows.items()):
        tab_period = _parse_period_from_company_pnl_tab(tab)
        for row in parse_company_pnl(rows, tab_period, tab):
            if row.period == tab_period:
                main_rows.append(row)
                continue
            kept = summary_by_period.get(row.period)
            if kept is None or kept[0] < order:
                summary_by_period[row.period] = (order, [row])
            elif kept[0] == order:
                kept[1].append(row)
    for _, rows in summary_by_period.values():
        main_rows.extend(rows)

    stats: dict = {"tabs": list(tab_rows)}
    if tab_rows:
        async with AsyncSessionLocal() as db:
            stats.update(await _sync_snapshot_table(db, CompanyPnlSnapshot, main_rows))
            await db.commit()
    if errors:
        stats["errors"] = errors
    logger.info("sheets_client: company_pnl за {} год синхронизирован — {}", year, stats)
    return stats


async def sync_services_budget_year(year: int) -> dict:
    """«Бюджет сервисов»: все месячные вкладки ("Январь 2026" ... "Декабрь 2026")
    за год, найденные по списку вкладок файла. Нечитаемая вкладка не мешает
    остальным (ошибки — в stats["errors"])."""
    settings = get_settings()
    if not settings.google_sheets_service_account_json_b64:
        return {"skipped": True}

    spreadsheet_id = settings.google_services_budget_spreadsheet_id
    client = GoogleSheetsClient(settings.google_sheets_service_account_json_b64)
    tab_rows: dict[str, list[list]] = {}
    errors: dict[str, str] = {}
    try:
        titles = await client.list_tab_titles(spreadsheet_id)
        tabs = sorted(
            (t for t in titles if (p := _services_tab_period(t)) and p.year == year),
            key=_services_tab_period,
        )
        if not tabs:
            raise SyncUserError(f"В файле нет вкладок за {year} год вида «Месяц {year}» (например «Октябрь {year}»).")
        for tab in tabs:
            try:
                tab_rows[tab] = await client.get_values(spreadsheet_id, tab)
            except Exception as exc:
                logger.exception("sheets_client: вкладка {} не прочитана", tab)
                errors[tab] = explain_sync_error(exc, tab)
    finally:
        await client.aclose()

    parsed: list[ParsedRow] = []
    for tab, rows in tab_rows.items():
        parsed.extend(parse_services_budget(rows, tab))

    stats: dict = {"tabs": list(tab_rows)}
    if tab_rows:
        async with AsyncSessionLocal() as db:
            stats.update(await _sync_snapshot_table(db, ServiceBudgetSnapshot, parsed))
            await db.commit()
    if errors:
        stats["errors"] = errors
    logger.info("sheets_client: services_budget за {} год синхронизирован — {}", year, stats)
    return stats


async def sync_services_budget(tab_name: str) -> dict:
    """Одна вкладка — для разового бэкфилла."""
    settings = get_settings()
    if not settings.google_sheets_service_account_json_b64:
        return {"skipped": True}
    client = GoogleSheetsClient(settings.google_sheets_service_account_json_b64)
    try:
        rows = await client.get_values(settings.google_services_budget_spreadsheet_id, tab_name)
    finally:
        await client.aclose()
    parsed = parse_services_budget(rows, tab_name)
    async with AsyncSessionLocal() as db:
        stats = await _sync_snapshot_table(db, ServiceBudgetSnapshot, parsed)
        await db.commit()
    logger.info("sheets_client: services_budget ({}) синхронизирован — {}", tab_name, stats)
    return stats


SOURCE_LABELS = {
    "outstaff_pnl": "Специалисты",
    "outsource_budget": "Клиенты",
    "company_pnl": "P&L компании",
    "services_budget": "Сервисы",
}

# Результат последнего прогона по источнику (в памяти процесса — после деплоя
# обнуляется, это только подсказка в UI, не архив). Нужен, чтобы ночная
# синхронизация, упавшая без свидетелей, была видна на странице, а не только
# в логах сервера.
_last_run: dict[str, dict] = {}


_TABS_TTL_SECONDS = 600
_tabs_cache: dict[str, tuple[float, list[dict]]] = {}


async def _cached_tabs(spreadsheet_id: str) -> list[dict] | None:
    """Вкладки файла (title + gid) для ссылок «имя -> его вкладка». Кэш в памяти
    на 10 минут — вкладки заводят редко, а страница запрашивает список при
    каждом открытии. None — ключ Google не настроен."""
    settings = get_settings()
    if not settings.google_sheets_service_account_json_b64:
        return None
    now = time.monotonic()
    cached = _tabs_cache.get(spreadsheet_id)
    if cached and now - cached[0] < _TABS_TTL_SECONDS:
        return cached[1]
    client = GoogleSheetsClient(settings.google_sheets_service_account_json_b64)
    try:
        tabs = await client.list_tabs(spreadsheet_id)
    finally:
        await client.aclose()
    _tabs_cache[spreadsheet_id] = (now, tabs)
    return tabs


async def get_outsource_budget_tabs() -> list[dict] | None:
    return await _cached_tabs(get_settings().google_outsource_budget_spreadsheet_id)


async def get_services_budget_tabs() -> list[dict] | None:
    return await _cached_tabs(get_settings().google_services_budget_spreadsheet_id)


_TAB_CONTENT_TTL_SECONDS = 180
_TAB_CONTENT_MAX_ROWS = 400
_TAB_CONTENT_MAX_COLS = 40
_tab_content_cache: dict[tuple[str, int], tuple[float, dict]] = {}


def _shape_tab_grid(raw_rows: list[list]) -> dict:
    """Лист -> прямоугольная сетка строк: хвостовые пустые строки/колонки срезаны,
    всё приведено к строкам, размер ограничен (вкладка клиента — десятки строк, а
    не тысячи; лимит защищает страницу от случайно огромного листа)."""
    rows = [["" if cell is None else str(cell) for cell in row] for row in raw_rows]
    while rows and not any(cell.strip() for cell in rows[-1]):
        rows.pop()
    width = 0
    for row in rows:
        last = max((i for i, cell in enumerate(row) if cell.strip()), default=-1)
        width = max(width, last + 1)
    total_rows, total_cols = len(rows), width
    rows = [row[:width] + [""] * (width - len(row[:width])) for row in rows]
    truncated = total_rows > _TAB_CONTENT_MAX_ROWS or total_cols > _TAB_CONTENT_MAX_COLS
    rows = [row[:_TAB_CONTENT_MAX_COLS] for row in rows[:_TAB_CONTENT_MAX_ROWS]]
    return {"rows": rows, "total_rows": total_rows, "total_cols": total_cols, "truncated": truncated}


async def get_outsource_tab_content(gid: int) -> dict | None:
    """Содержимое вкладки «Бюджета Аутсорса» по gid — «то же, что в Google Таблице»,
    только на нашей стороне. Читается вживую (не зеркалится в БД) и кэшируется на
    3 минуты. Название вкладки берётся из списка вкладок файла, а не от клиента —
    произвольный диапазон так запросить нельзя. None — ключ Google не настроен;
    LookupError — вкладки с таким gid нет."""
    settings = get_settings()
    if not settings.google_sheets_service_account_json_b64:
        return None
    spreadsheet_id = settings.google_outsource_budget_spreadsheet_id
    tabs = await _cached_tabs(spreadsheet_id) or []
    tab = next((t for t in tabs if t["gid"] == gid), None)
    if tab is None:
        raise LookupError(f"вкладка gid={gid} не найдена")

    now = time.monotonic()
    cached = _tab_content_cache.get((spreadsheet_id, gid))
    if cached and now - cached[0] < _TAB_CONTENT_TTL_SECONDS:
        return cached[1]

    client = GoogleSheetsClient(settings.google_sheets_service_account_json_b64)
    try:
        raw = await client.get_display_values(spreadsheet_id, tab["title"])
    finally:
        await client.aclose()
    content = {
        "title": tab["title"],
        "gid": gid,
        **_shape_tab_grid(raw),
        "fetched_at": datetime.utcnow(),
    }
    _tab_content_cache[(spreadsheet_id, gid)] = (now, content)
    return content


def explain_sync_error(exc: Exception, tab: str | None = None) -> str:
    """Человеческое объяснение вместо "400 Bad Request" — что именно не так
    и что с этим делать."""
    if isinstance(exc, SyncUserError):
        return str(exc)
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        try:
            api_message = exc.response.json().get("error", {}).get("message", "")
        except ValueError:
            api_message = ""
        if "Office file" in api_message or "not supported for this document" in api_message:
            return (
                "Файл в Google Диске — это Excel (.xlsx), а не Google Таблица, и Google такие файлы не отдаёт. "
                "Нужно открыть его в Диске и выбрать «Файл → Сохранить как Google Таблицу», "
                "после этого передать новую ссылку на файл."
            )
        if status == 400 and "Unable to parse range" in api_message:
            return f"В файле нет вкладки «{tab}» — возможно, бухгалтер ещё не завёл её или назвал иначе."
        if status == 403:
            return "У сервисного аккаунта нет доступа к файлу — его нужно расшарить на аккаунт синхронизации."
        if status == 404:
            return "Файл не найден — проверьте ID таблицы в настройках сервера."
        return f"Google вернул ошибку {status}: {api_message or 'без пояснения'}"
    return f"Внутренняя ошибка: {exc}"


async def _sync_outsource_projects() -> dict:
    """Таблицы проектов («Аутсорс»): вкладки клиентов с правкой — см. outsource_projects."""
    from app.services.outsource_projects import sync_all_project_tabs

    return await sync_all_project_tabs()


async def run_sheets_sync(
    year: int | None = None, source: str | None = None, tab: str | None = None, nightly: bool | None = None
) -> dict:
    """Прогоняет источники. Каждый изолирован: сломанный источник не роняет
    остальные и не валит ночной cron. Возвращает по каждому источнику
    {"ok": bool, "stats": {...}} или {"ok": False, "error": "<по-человечески>"}.

    year — год, который выбрал пользователь: для специалистов это годовая
    вкладка ("PnL_2026"), для P&L компании — все месячные вкладки этого года
    сразу ("Январь_26" ... "Декабрь_26", найденные по списку вкладок файла).
    Источник "Клиенты" всегда читает единственную текущую вкладку. Без year
    (ночной cron) — текущий год, а в январе ещё и прошлый: закрытый декабрь
    бухгалтер может править после 1-го числа.

    source/tab — для разового бэкфилла одной вкладки (старый контракт).
    nightly=True — режим планировщика для одного источника (текущий год, в январе
    ещё и прошлый), используется ночным запуском включённых модулей."""
    settings = get_settings()
    if not settings.google_sheets_service_account_json_b64:
        return {"skipped": True}

    if nightly is None:
        nightly = year is None and source is None
    year = year or date.today().year

    async def run_company() -> dict:
        if tab and source == "company_pnl":
            return await sync_company_pnl(tab)
        stats = await sync_company_pnl_year(year)
        if nightly and date.today().month == 1:
            try:
                await sync_company_pnl_year(year - 1)
            except Exception as exc:
                logger.warning("sheets_client: прошлый год не засинкан — {}", exc)
        return stats

    async def run_services(tab_name: str | None) -> dict:
        if tab_name and source == "services_budget":
            return await sync_services_budget(tab_name)
        stats = await sync_services_budget_year(year)
        if nightly and date.today().month == 1:
            try:
                await sync_services_budget_year(year - 1)
            except Exception as exc:
                logger.warning("sheets_client: прошлый год сервисов не засинкан — {}", exc)
        return stats

    jobs = [
        (
            "outstaff_pnl",
            tab if source == "outstaff_pnl" and tab else f"PnL_{year}" if not nightly else settings.google_outstaff_pnl_tab,
            lambda t: sync_outstaff_pnl(t),
        ),
        ("outsource_budget", None, lambda _t: sync_outsource_budget()),
        ("outsource_projects", None, lambda _t: _sync_outsource_projects()),
        ("company_pnl", tab, lambda _t: run_company()),
        ("services_budget", tab, lambda t: run_services(t)),
    ]

    results: dict[str, dict] = {}
    for name, tab_name, fn in jobs:
        if source and name != source:
            continue
        try:
            stats = await fn(tab_name)
            errors = stats.pop("errors", None) if isinstance(stats, dict) else None
            if errors:
                message = "; ".join(f"«{t}»: {m}" for t, m in errors.items())
                results[name] = {"ok": False, "error": message, "stats": stats}
                _last_run[name] = {"at": datetime.utcnow(), "error": message}
            else:
                results[name] = {"ok": True, "stats": stats}
                _last_run[name] = {"at": datetime.utcnow(), "error": None}
        except Exception as exc:
            logger.exception("sheets_client: источник {} упал в run_sheets_sync", name)
            message = explain_sync_error(exc, tab_name)
            results[name] = {"ok": False, "error": message}
            _last_run[name] = {"at": datetime.utcnow(), "error": message}

    return results


async def get_sync_status(db: AsyncSession) -> dict:
    settings = get_settings()
    configured = bool(settings.google_sheets_service_account_json_b64)

    async def _table_status(model, source_name):
        last_seen = await db.execute(select(func.max(model.last_seen_at)))
        current_rows = await db.execute(select(func.count()).select_from(model).where(model.valid_to.is_(None)))
        periods = await db.execute(
            select(model.period).distinct().where(model.valid_to.is_(None)).order_by(model.period)
        )
        return {
            "last_synced_at": last_seen.scalar_one_or_none(),
            "current_rows": current_rows.scalar_one(),
            # источники — тестовые таблицы бухгалтера, синканы не за все периоды
            # (см. CLAUDE.md) — фронт показывает это явно, а не оставляет
            # непонятную пустую страницу при выборе несинканного месяца.
            "available_periods": [p for (p,) in periods.all()],
            "last_error": (_last_run.get(source_name) or {}).get("error"),
        }

    return {
        "configured": configured,
        "outstaff_pnl": await _table_status(OutstaffPnlSnapshot, "outstaff_pnl"),
        "outsource_budget": await _table_status(OutsourceBudgetSnapshot, "outsource_budget"),
        "company_pnl": await _table_status(CompanyPnlSnapshot, "company_pnl"),
        "services_budget": await _table_status(ServiceBudgetSnapshot, "services_budget"),
    }

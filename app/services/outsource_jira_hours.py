"""Часы из Jira в таблицах проектов («Аутсорс», #39).

Откуда часы: `jira_worklog_sync` (сотрудник × проект Jira × месяц) — те же данные,
что мы собираем для сотрудников. Как попадают в таблицу проекта:

- вкладка клиента связана с ключами проектов Jira (`jira_project_links`);
- строка проекта связана с сотрудником (`employee_id`): автоматически по точному
  ФИО, остальное — вручную;
- месяц берётся из метки блока строки (`01.08-31.08`, `Август 2026`, `август`…);
- часы идут в «Факт → Расход (ч)» (отработано людьми); «Доход (ч)» — из таблицы.

Пустая (или 0) ячейка заполняется сама — и часами, и ставкой «Себес» из карточки разработчика; если значение уже есть и отличается — предлагается
кнопкой «Принять» (правка защищена так же, как расхождения с таблицей в #17).

Чистая логика — без БД; запросы делает вызывающий код.
"""

from __future__ import annotations

import re
from datetime import date

# основы русских названий месяцев (покрывают «август», «августа», «августе»)
_MONTH_STEMS = (
    ("январ", 1), ("феврал", 2), ("март", 3), ("апрел", 4), ("мая", 5), ("май", 5),
    ("июн", 6), ("июл", 7), ("август", 8), ("сентябр", 9), ("октябр", 10),
    ("ноябр", 11), ("декабр", 12),
)

JIRA_FIELD = "fact_expense_hours"  # куда пишем часы из Jira


def _infer_year(month: int, today: date) -> int:
    """Год, если в метке его нет: ближайший прошедший такой месяц."""
    return today.year if month <= today.month else today.year - 1


def parse_period_label(label: str | None, today: date | None = None) -> date | None:
    """Метка блока месяца -> первое число месяца (или None, если не разобрать).

    Форматы из реальных вкладок: «01.08-31.08», «01.08 - 31.08», «Август 2026»,
    «Август 26», «август», «1-10 октября». Год из метки берётся, если он правдоподобен
    (не позже следующего года — в одной вкладке опечатка «август 2028»)."""
    if not label:
        return None
    today = today or date.today()
    text = re.sub(r"\s+", " ", label.lower())

    month: int | None = None
    m = re.search(r"\b(\d{1,2})\.(\d{1,2})\b", text)
    if m and 1 <= int(m.group(2)) <= 12:
        month = int(m.group(2))
    if month is None:
        for stem, number in _MONTH_STEMS:
            if re.search(rf"\b{stem}", text):
                month = number
                break
    if month is None:
        return None

    year: int | None = None
    ym = re.search(r"\b(20\d{2})\b", text)
    if ym and int(ym.group(1)) <= today.year + 1:
        year = int(ym.group(1))
    else:
        short = re.search(r"(?<![\d.])(\d{2})(?![\d.])\s*$", text.split("(")[0].strip())
        if short and re.search(r"[а-я]", text):
            candidate = 2000 + int(short.group(1))
            if candidate <= today.year + 1:
                year = candidate
    return date(year or _infer_year(month, today), month, 1)


def hours_for_row(
    employee_id,
    period: date | None,
    hours_by_employee_period: dict[tuple, float],
) -> float | None:
    """Часы сотрудника за месяц по проекту (сумма по связанным ключам Jira). Нет
    привязки, периода или записей — None: не «0 часов», а «не знаем»."""
    if employee_id is None or period is None:
        return None
    value = hours_by_employee_period.get((employee_id, period))
    return None if value is None else round(float(value), 4)


def jira_suggestion(current: float | None, jira: float | None) -> dict | None:
    """Что показать пользователю про часы Jira относительно значения в ячейке.

    - нет данных Jira — ничего;
    - ячейка пуста — «fill» (заполним сами);
    - совпало — «same»;
    - иначе — «diff» с кнопкой «Принять»."""
    if jira is None:
        return None
    if current is None:
        return {"kind": "fill", "value": jira, "current": None}
    if abs(float(current) - jira) < 0.01:
        return {"kind": "same", "value": jira, "current": float(current)}
    return {"kind": "diff", "value": jira, "current": float(current)}


def link_by_name(person_name: str | None, employees: list[dict]) -> str | None:
    """id сотрудника при точном совпадении ФИО (набор слов, регистр и порядок не важны);
    при неоднозначности или отсутствии — None (привязывает человек)."""
    def toks(value: str | None) -> frozenset[str]:
        cleaned = re.sub(r"[^а-яa-z0-9 ]", " ", (value or "").lower().replace("ё", "е"))
        return frozenset(t for t in cleaned.split() if t)

    wanted = toks(person_name)
    if len(wanted) < 2:
        return None
    matches = [e["id"] for e in employees if toks(e["full_name"]) == wanted]
    return matches[0] if len(matches) == 1 else None


def link_employee(person_name: str | None, employees: list[dict]) -> str | None:
    """Сотрудник для строки таблицы: точное совпадение ФИО, иначе нечёткое (транслитерация,
    отчество, порядок слов — `same_person`). Однозначно или никак: при нескольких кандидатах
    берём единственного активного, иначе None — привязывает человек."""
    exact = link_by_name(person_name, employees)
    if exact is not None:
        return exact
    from app.services.jira_developers import same_person

    found = [
        e for e in employees
        if same_person(person_name, None, {"full_name": e["full_name"], "email": e.get("email")})
    ]
    if len(found) > 1:
        found = [e for e in found if e.get("is_active", True)]
    return found[0]["id"] if len(found) == 1 else None


# ── БД ─────────────────────────────────────────────────────────────────────

async def load_jira_context(db, tab_gid: int):
    """(ключи проектов Jira вкладки, сотрудники — и деактивированные: их часы тоже учитываются) для таблицы проекта."""
    from sqlalchemy import select

    from app.models import Employee, JiraProjectLink

    keys = [
        r[0]
        for r in (
            await db.execute(select(JiraProjectLink.jira_project_key).where(JiraProjectLink.tab_gid == tab_gid))
        ).all()
    ]
    employees = [
        {"id": e.id, "full_name": e.full_name, "email": (e.email or "").lower() or None,
         "jira_staff_key": e.jira_staff_key, "jira_developer_key": e.jira_developer_key,
         "jira_developer_keys": e.jira_developer_keys,
         "is_active": e.is_active}
        for e in (await db.execute(select(Employee).order_by(Employee.is_active.desc()))).scalars().all()
    ]
    return keys, employees


async def load_hours(db, project_keys: list[str], periods: set[date]) -> dict[tuple, float]:
    """{(employee_id, month): часы} по ключам проектов Jira за указанные месяцы."""
    from sqlalchemy import func, select

    from app.models import JiraWorklogSync

    if not project_keys or not periods:
        return {}
    rows = await db.execute(
        select(JiraWorklogSync.employee_id, JiraWorklogSync.period, func.sum(JiraWorklogSync.hours))
        .where(JiraWorklogSync.jira_project_key.in_(project_keys), JiraWorklogSync.period.in_(periods))
        .group_by(JiraWorklogSync.employee_id, JiraWorklogSync.period)
    )
    return {(emp, period): float(hours) for emp, period, hours in rows.all()}


async def load_all_hours(db, project_keys: list[str]) -> dict[tuple, float]:
    """{(employee_id, месяц): часы} по ключам проектов Jira за все месяцы, что есть в синке."""
    from sqlalchemy import func, select

    from app.models import JiraWorklogSync

    if not project_keys:
        return {}
    rows = await db.execute(
        select(JiraWorklogSync.employee_id, JiraWorklogSync.period, func.sum(JiraWorklogSync.hours))
        .where(JiraWorklogSync.jira_project_key.in_(project_keys))
        .group_by(JiraWorklogSync.employee_id, JiraWorklogSync.period)
    )
    return {(emp, period): float(hours) for emp, period, hours in rows.all()}


async def auto_link_rows(db, rows, employees: list[dict]) -> int:
    """Привязывает строки без сотрудника по точному ФИО; ручную привязку не трогает."""
    changed = 0
    for row in rows:
        if row.employee_id is None and row.person_name:
            emp_id = link_employee(row.person_name, employees)
            if emp_id is not None:
                row.employee_id = emp_id
                row.employee_link_source = "auto"
                changed += 1
    return changed


def _is_empty(value) -> bool:
    """Пустая ячейка для автозаполнения: нет значения или 0 (в таблицах «нет данных» часто 0)."""
    return value is None or abs(float(value)) < 1e-9


def fill_row_from_jira(
    row, hours: dict, developer: dict | None, period: date | None, now, history_cls=None, db=None, fill_hours: bool = True
) -> dict:
    """Заполняет пустые (None/0) «Факт → Расход (ч)» часами Jira и «Себес» ставкой карточки
    разработчика. Заполненное помечается правленым — следующий синк таблицы его не сотрёт;
    ненулевое отличающееся не трогаем (его показывает подсказка «Принять»)."""
    done = {"hours": False, "rate": False}
    value = hours_for_row(row.employee_id, period, hours)
    if fill_hours and value is not None and value > 0 and _is_empty(row.fact_expense_hours):
        row.fact_expense_hours = value
        row.edited_fields = sorted(set(row.edited_fields or []) | {JIRA_FIELD})
        done["hours"] = True
    rate = (developer or {}).get("cost_by_contract")
    if rate is not None and rate > 0 and _is_empty(row.cost_rate):
        old = row.cost_rate
        row.cost_rate = rate
        row.edited_fields = sorted(set(row.edited_fields or []) | {"cost_rate"})
        if db is not None and history_cls is not None:
            db.add(
                history_cls(
                    row_id=row.id, changed_at=now, changed_by="jira", field="cost_rate",
                    old_value=None if old is None else str(old), new_value=str(rate),
                    period_label=row.period_label,
                )
            )
        done["rate"] = True
    if done["hours"] or done["rate"]:
        row.updated_at = now
    return done


_MONTH_NAMES = (
    "", "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
    "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь",
)


def pristine_jira_row(row) -> bool:
    """Строка из Jira, которую человек не трогал: правились только поля, что подставляет сама Jira."""
    if not set(row.edited_fields or []) <= {JIRA_FIELD, "cost_rate"}:
        return False
    manual = (
        "client_rate", "bmp_income_hours", "bmp_expense_hours", "op_income_hours", "op_expense_hours",
        "fact_income_hours", "other_expenses", "agreed_income_hours", "agreed_income_rub",
    )
    return all(getattr(row, f) is None for f in manual)


async def apply_jira_hours(db, tab_gid: int | None = None, today: date | None = None) -> dict:
    """Подтягивает Jira в таблицы проектов («Аутсорс»):

    - пустые (или 0) «Факт → Расход (ч)» и «Себес» строк таблицы — часами и ставкой из Jira;
    - люди с часами в проектах вкладки, которых нет в таблице месяца, — отдельные строки «из
      Jira» (ключ `jira:…`; месяц без блока в таблице получает блок «<Месяц> <Год>»);
      часы таких строк при каждом запуске обновляются из Jira (источник правды по затреканному).
    Часы берутся только у вкладок, связанных с проектами Jira (`jira_project_links`)."""
    import datetime as _dt
    import uuid as _uuid

    from sqlalchemy import select

    from app.models import Employee, OutsourceProjectRow, OutsourceProjectRowHistory
    from app.services.jira_developers import load_developers, resolve_developer
    from app.services.outsource_projects import JIRA_KEY_PREFIX

    stats = {"tabs": 0, "linked": 0, "filled": 0, "rates_filled": 0, "created": 0, "refreshed": 0, "merged": 0}
    gids = (
        [tab_gid]
        if tab_gid is not None
        else sorted({r[0] for r in (await db.execute(select(OutsourceProjectRow.tab_gid))).all()})
    )
    now = _dt.datetime.utcnow()
    developers = await load_developers(db)
    names = {e.id: e for e in (await db.execute(select(Employee))).scalars().all()}
    for gid in gids:
        keys, employees = await load_jira_context(db, gid)
        rows = (
            await db.execute(
                select(OutsourceProjectRow).where(
                    OutsourceProjectRow.tab_gid == gid, OutsourceProjectRow.missing_in_sheet.is_(False)
                )
            )
        ).scalars().all()
        if not rows:
            continue
        stats["tabs"] += 1
        stats["linked"] += await auto_link_rows(db, rows, employees)
        # месяцы с часами Jira — все, что есть по ключам вкладки, плюс месяцы блоков таблицы
        sheet_periods = {parse_period_label(r.period_label, today) for r in rows} - {None}
        hours = await load_all_hours(db, keys) if keys else {}
        periods = sheet_periods | {pr for (_, pr) in hours}
        emp_by_id = {e["id"]: e for e in employees}
        title = rows[0].tab_title

        by_key = {r.row_key: r for r in rows}
        linked_pairs = set()
        label_for: dict[date, str] = {}
        for row in rows:
            pr = parse_period_label(row.period_label, today)
            if pr is not None:
                label_for.setdefault(pr, row.period_label)
                if row.employee_id is not None and not row.row_key.startswith(JIRA_KEY_PREFIX):
                    linked_pairs.add((row.employee_id, pr))

        hours_taken: set = set()
        for row in list(rows):
            developer = resolve_developer(row.person_name, emp_by_id.get(row.employee_id), row.tab_title, developers)
            pr = parse_period_label(row.period_label, today)
            if (
                row.row_key.startswith(JIRA_KEY_PREFIX)
                and (row.employee_id, pr) in linked_pairs
                and pristine_jira_row(row)
            ):
                # человек уже есть в таблице этого месяца (привязали позже, чем создали строку из Jira):
                # строка из Jira — дубль, его часы и ставка идут в строку таблицы
                await db.delete(row)
                by_key.pop(row.row_key, None)
                stats["merged"] += 1
                continue
            if row.row_key.startswith(JIRA_KEY_PREFIX):
                value = hours_for_row(row.employee_id, pr, hours)
                if value is not None and abs(float(row.fact_expense_hours or 0) - value) > 0.005:
                    row.fact_expense_hours = value
                    row.updated_at = now
                    stats["refreshed"] += 1
            # один человек в двух строках таблицы за месяц (разные роли): часы Jira кладём только в первую,
            # иначе они удвоятся
            first_for_person = (row.employee_id, pr) not in hours_taken
            if row.employee_id is not None and not row.row_key.startswith(JIRA_KEY_PREFIX):
                hours_taken.add((row.employee_id, pr))
            done = fill_row_from_jira(
                row, hours, developer, pr, now, OutsourceProjectRowHistory, db, fill_hours=first_for_person
            )
            stats["filled"] += done["hours"]
            stats["rates_filled"] += done["rate"]

        position = 1000 + max((r.position for r in rows), default=0)
        for (emp_id, pr), value in sorted(hours.items(), key=lambda kv: (kv[0][1], str(kv[0][0]))):
            if value <= 0 or (emp_id, pr) in linked_pairs or pr not in periods:
                continue
            key = f"{JIRA_KEY_PREFIX}{pr.isoformat()}:{emp_id}"
            if key in by_key:
                continue
            emp = names.get(emp_id)
            if emp is None:
                continue
            developer = resolve_developer(emp.full_name, emp_by_id.get(emp_id), title, developers)
            position += 1
            new_row = OutsourceProjectRow(
                id=_uuid.uuid4(), tab_gid=gid, tab_title=title,
                period_label=label_for.get(pr) or f"{_MONTH_NAMES[pr.month]} {pr.year}",
                row_key=key, position=position, person_name=emp.full_name,
                role=(developer or {}).get("role"), fact_expense_hours=round(value, 4),
                sheet_values={}, edited_fields=[JIRA_FIELD], acked_values={},
                employee_id=emp_id, employee_link_source="auto",
                last_seen_at=now, created_at=now, updated_at=now,
            )
            rate = (developer or {}).get("cost_by_contract")
            if rate is not None and rate > 0:
                new_row.cost_rate = rate
                new_row.edited_fields = sorted({JIRA_FIELD, "cost_rate"})
            db.add(new_row)
            stats["created"] += 1
    await db.commit()
    return stats


def blank(field: str, value) -> bool:
    """«Пусто» для решения, откуда брать значение: нет значения или 0 (в таблицах «нет данных» — часто 0);
    текст — пустая строка."""
    if value is None:
        return True
    if field in ("person_name", "role"):
        return not str(value).strip()
    return abs(float(value)) < 1e-9


def plan_accept_all(
    current: dict, sheet: dict, jira: dict, prefer: str
) -> dict[str, tuple[object, str]]:
    """Что менять в строке при «принять все расхождения»: {поле: (новое значение, источник)}.

    prefer = sheet|jira — кому верить при расхождении двух непустых значений. Если в одном из
    источников пусто — берём из того, где не пусто, независимо от выбора. Jira знает только часы
    «Факт → Расход» и «Себес»; остальные поля — только «моё» против таблицы: при prefer=jira их
    заменяем значением таблицы лишь там, где у нас пусто (Jira тут мнения не имеет)."""
    from app.services.outsource_projects import EDITABLE_FIELDS, _same

    changes: dict[str, tuple[object, str]] = {}
    for field in EDITABLE_FIELDS:
        mine, theirs = current.get(field), sheet.get(field)
        jira_value = jira.get(field)
        if field in jira:
            order = [("sheet", theirs), ("jira", jira_value)]
            if prefer == "jira":
                order.reverse()
            target = next(((src, v) for src, v in order if not blank(field, v)), None)
        else:
            if blank(field, theirs):
                target = None
            elif prefer == "sheet" or blank(field, mine):
                target = ("sheet", theirs)
            else:
                target = None
        if target is None:
            continue
        source, value = target
        if not _same(mine, value):
            changes[field] = (value, source)
    return changes


async def accept_all_discrepancies(
    db, prefer: str, tab_gid: int | None = None, period_label: str | None = None,
    user_email: str | None = None, dry_run: bool = False, today: date | None = None,
) -> dict:
    """«Принять все расхождения» по таблицам проектов: перезаписать из таблицы или из Jira,
    а где в одном месте пусто — взять из того, где не пусто (`plan_accept_all`).
    `dry_run` — только посчитать, ничего не менять."""
    import datetime as _dt

    from sqlalchemy import select

    from app.models import OutsourceProjectRow, OutsourceProjectRowHistory
    from app.services.jira_developers import load_developers, resolve_developer
    from app.services.outsource_projects import HISTORY_FIELDS, _row_values

    stats = {"rows": 0, "cells": 0, "from_sheet": 0, "from_jira": 0}
    gids = (
        [tab_gid]
        if tab_gid is not None
        else sorted({r[0] for r in (await db.execute(select(OutsourceProjectRow.tab_gid))).all()})
    )
    now = _dt.datetime.utcnow()
    developers = await load_developers(db)
    for gid in gids:
        keys, employees = await load_jira_context(db, gid)
        query = select(OutsourceProjectRow).where(
            OutsourceProjectRow.tab_gid == gid, OutsourceProjectRow.missing_in_sheet.is_(False)
        )
        if period_label is not None:
            query = query.where(OutsourceProjectRow.period_label == period_label)
        rows = (await db.execute(query)).scalars().all()
        if not rows:
            continue
        emp_by_id = {e["id"]: e for e in employees}
        hours = await load_all_hours(db, keys) if keys else {}
        for row in rows:
            if row.row_key.startswith("jira:"):
                continue   # строки из Jira: сверять не с чем, часы и так обновляются из Jira
            developer = resolve_developer(row.person_name, emp_by_id.get(row.employee_id), row.tab_title, developers)
            jira_values = {}
            hrs = hours_for_row(row.employee_id, parse_period_label(row.period_label, today), hours)
            if hrs is not None:
                jira_values[JIRA_FIELD] = hrs
            if developer and developer.get("cost_by_contract") is not None:
                jira_values["cost_rate"] = developer["cost_by_contract"]
            plan = plan_accept_all(_row_values(row), row.sheet_values or {}, jira_values, prefer)
            if not plan:
                continue
            stats["rows"] += 1
            stats["cells"] += len(plan)
            stats["from_sheet"] += sum(1 for _, src in plan.values() if src == "sheet")
            stats["from_jira"] += sum(1 for _, src in plan.values() if src == "jira")
            if dry_run:
                continue
            edited = set(row.edited_fields or [])
            acked = dict(row.acked_values or {})
            for field, (value, source) in plan.items():
                old = getattr(row, field)
                setattr(row, field, value)
                if source == "sheet":
                    edited.discard(field)      # значение таблицы — правка снята, синк снова ведёт поле
                    acked.pop(field, None)
                else:
                    edited.add(field)          # значение Jira — как «моё», таблица его не перезапишет
                if field in HISTORY_FIELDS and str(old) != str(value):
                    db.add(
                        OutsourceProjectRowHistory(
                            row_id=row.id, changed_at=now,
                            changed_by="jira" if source == "jira" else (user_email or "user"),
                            field=field, old_value=None if old is None else str(old),
                            new_value=None if value is None else str(value), period_label=row.period_label,
                        )
                    )
            row.edited_fields = sorted(edited)
            row.acked_values = acked
            row.updated_at = now
    if not dry_run:
        await db.commit()
    return stats

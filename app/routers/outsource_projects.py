"""Таблицы проектов («Аутсорс»): чтение, правка ячеек, расхождения с таблицей, история.

Правят и admin, и accountant (это рабочие данные финансистов). Синхронизация —
в составе модуля «Аутсорс» (`POST /api/sheets-sync/run` с `source=outsource_projects`)
или отдельно для одной вкладки здесь (admin).
"""

from __future__ import annotations

import uuid
from typing import Literal
from datetime import date, datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user, require_admin
from app.config import get_settings
from app.db.database import get_db
from app.models import Employee, JiraProjectLink, OutsourceProjectRow, OutsourceProjectRowHistory
from app.services.outsource_projects import (
    EDITABLE_FIELDS,
    HISTORY_FIELDS,
    INPUT_FIELDS,
    _row_values,
    compute_row,
    alt_totals,
    col_letter,
    compute_totals,
    discrepancies,
)

from app.services.jira_developers import load_developers, load_monthly_staff_rates, resolve_developer  # noqa: E402
from app.services.outsource_jira_hours import (  # noqa: E402
    JIRA_FIELD,
    accept_all_discrepancies,
    apply_jira_hours,
    auto_link_rows,
    fill_row_from_jira,
    hours_for_row,
    jira_suggestion,
    load_hours,
    load_jira_context,
    parse_period_label,
)

router = APIRouter(prefix="/api/outsource-projects", tags=["outsource-projects"])


class ProjectRowOut(BaseModel):
    id: uuid.UUID
    period_label: str
    position: int
    person_name: str | None
    role: str | None
    values: dict           # входы: ставки, часы, прочие расходы, согласовано
    computed: dict         # доход/расход/результат по блокам
    edited_fields: list[str]
    discrepancies: dict    # поле -> {mine, sheet}
    warnings: list | None
    missing_in_sheet: bool
    employee_id: uuid.UUID | None = None          # сотрудник, чьи часы идут из Jira
    employee_name: str | None = None
    employee_link_source: str | None = None       # auto | manual
    jira_hours: float | None = None               # отработано в Jira за период по проекту
    jira_suggestion: dict | None = None           # fill | same | diff для «Факт → Расход (ч)»
    jira_rate: float | None = None                # Cost By Contract разработчика из Jira (себес)
    jira_rate_issue: str | None = None            # ключ задачи Developer, откуда взята ставка
    jira_rate_suggestion: dict | None = None      # fill | same | diff для «Себес без НДС»
    jira_rate_info: dict | None = None            # месячная ставка штата из Jira (не подставляется в ₽/ч): {issue_key, amount, unit}
    source: str = "sheet"                         # sheet | jira — строка создана из таблицы или из Jira
    sheet_values: dict = {}                       # значения таблицы бухгалтера (последний снимок)
    sheet_cells: dict = {}                        # поле -> ячейка листа (A1), для «посмотреть в таблице»


class ProjectTableOut(BaseModel):
    tab_gid: int
    tab_title: str
    period_labels: list[str]
    period_label: str | None
    rows: list[ProjectRowOut]
    totals: dict
    last_synced_at: datetime | None
    jira: dict | None = None  # period, project_keys, total_hours, field
    sheet_totals: dict | None = None   # «Итого», если принять значения таблицы бухгалтера (None — таблицы нет)
    jira_totals: dict | None = None    # «Итого», если принять часы и себес из Jira (None — Jira не подключена)
    month_found: bool | None = None  # запрошенный `period` есть в таблице проекта (None — месяц не запрашивали)


class ProjectTabOut(BaseModel):
    tab_gid: int
    tab_title: str
    rows: int
    discrepancies: int
    last_synced_at: datetime | None


class RowPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")  # расчётные колонки править нельзя

    person_name: str | None = None
    role: str | None = None
    client_rate: float | None = None
    cost_rate: float | None = None
    bmp_income_hours: float | None = None
    bmp_expense_hours: float | None = None
    op_income_hours: float | None = None
    op_expense_hours: float | None = None
    fact_income_hours: float | None = None
    fact_expense_hours: float | None = None
    other_expenses: float | None = None
    agreed_income_hours: float | None = None
    agreed_income_rub: float | None = None


class AcceptRequest(BaseModel):
    field: str
    keep_mine: bool = False  # True — оставить своё и не напоминать, пока таблица не изменится


class HistoryOut(BaseModel):
    changed_at: datetime
    changed_by: str
    field: str
    old_value: str | None
    new_value: str | None
    period_label: str | None


def _serialize(
    row: OutsourceProjectRow,
    employee_names: dict | None = None,
    hours: dict | None = None,
    period: date | None = None,
    developer: dict | None = None,
    rate_info: dict | None = None,
) -> ProjectRowOut:
    values = _row_values(row)
    inputs = {k: values[k] for k in INPUT_FIELDS}
    edited = set(row.edited_fields or [])
    jira_hours = hours_for_row(row.employee_id, period, hours or {})
    return ProjectRowOut(
        id=row.id,
        period_label=row.period_label,
        position=row.position,
        person_name=row.person_name,
        role=row.role,
        values=inputs,
        computed=compute_row(values),
        edited_fields=sorted(edited),
        discrepancies=discrepancies(values, edited, row.sheet_values or {}, row.acked_values or {}),
        warnings=row.parse_warnings,
        missing_in_sheet=row.missing_in_sheet,
        employee_id=row.employee_id,
        employee_name=(employee_names or {}).get(row.employee_id),
        employee_link_source=row.employee_link_source,
        jira_hours=jira_hours,
        jira_suggestion=jira_suggestion(inputs.get(JIRA_FIELD), jira_hours),
        source="jira" if row.row_key.startswith("jira:") else "import" if row.row_key.startswith("import:") else "sheet",
        sheet_values=row.sheet_values or {},
        sheet_cells=(
            {f: f"{col_letter(c)}{row.position}" for f, c in (row.sheet_cols or {}).items()}
            if not row.row_key.startswith(("jira:", "import:")) else {}
        ),
        jira_rate=developer.get("cost_by_contract") if developer else None,
        jira_rate_issue=developer.get("issue_key") if developer else None,
        jira_rate_suggestion=jira_suggestion(
            inputs.get("cost_rate"), developer.get("cost_by_contract") if developer else None
        ),
        jira_rate_info=rate_info if developer is None else None,
    )


@router.get("/tabs", response_model=list[ProjectTabOut])
async def list_tabs(db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    rows = (await db.execute(select(OutsourceProjectRow))).scalars().all()
    tabs: dict[int, ProjectTabOut] = {}
    for row in rows:
        tab = tabs.setdefault(
            row.tab_gid,
            ProjectTabOut(tab_gid=row.tab_gid, tab_title=row.tab_title, rows=0, discrepancies=0, last_synced_at=None),
        )
        tab.rows += 1
        tab.discrepancies += len(_serialize(row).discrepancies)
        if row.last_seen_at and (tab.last_synced_at is None or row.last_seen_at > tab.last_synced_at):
            tab.last_synced_at = row.last_seen_at
    return sorted(tabs.values(), key=lambda t: t.tab_title)


class JournalItem(BaseModel):
    changed_at: datetime
    changed_by: str
    tab_gid: int
    tab_title: str
    period_label: str
    person_name: str | None
    field: str
    old_value: str | None
    new_value: str | None


@router.get("/journal", response_model=list[JournalItem])
async def journal(
    tab_gid: int | None = None,
    changed_by: str | None = None,
    limit: int = 300,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """Журнал изменений по всем проектам: ФИО, роль, ставки (из таблицы, у нас и из Jira)."""
    query = (
        select(OutsourceProjectRowHistory, OutsourceProjectRow, Employee.full_name)
        .join(OutsourceProjectRow, OutsourceProjectRow.id == OutsourceProjectRowHistory.row_id)
        .outerjoin(Employee, Employee.id == OutsourceProjectRow.employee_id)
        .order_by(OutsourceProjectRowHistory.changed_at.desc())
        .limit(min(max(limit, 1), 1000))
    )
    if tab_gid is not None:
        query = query.where(OutsourceProjectRow.tab_gid == tab_gid)
    if changed_by:
        query = query.where(OutsourceProjectRowHistory.changed_by == changed_by)
    return [
        JournalItem(
            changed_at=h.changed_at, changed_by=h.changed_by, tab_gid=r.tab_gid, tab_title=r.tab_title,
            period_label=h.period_label or r.period_label, person_name=emp_name or r.person_name, field=h.field,
            old_value=h.old_value, new_value=h.new_value,
        )
        for h, r, emp_name in (await db.execute(query)).all()
    ]


class MonthsOut(BaseModel):
    months: list[date]  # первые числа месяцев, по которым есть строки в таблицах проектов


@router.get("/months", response_model=MonthsOut)
async def project_months(db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    """Месяцы, по которым есть данные в таблицах проектов (таблица бухгалтера и Jira) — для
    выбора месяца на странице «Аутсорс»: бюджет клиентов хранит только текущий месяц."""
    labels = (await db.execute(select(OutsourceProjectRow.period_label).distinct())).scalars().all()
    months = {m for m in (parse_period_label(label) for label in labels) if m is not None}
    return MonthsOut(months=sorted(months))


class ProjectSummaryOut(BaseModel):
    tab_gid: int
    tab_title: str
    period_label: str
    rows: int
    jira_rows: int
    totals: dict[str, float]


@router.get("/summary", response_model=list[ProjectSummaryOut])
async def project_summary(period: date, db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    """Итоги по каждому проекту за месяц (строка «Итого» таблицы проекта) — сводка страницы
    «Аутсорс» для месяцев без бюджета клиентов и просто как обзор по проектам."""
    wanted = period.replace(day=1)
    rows = (await db.execute(select(OutsourceProjectRow).order_by(OutsourceProjectRow.position))).scalars().all()
    groups: dict[tuple, list] = {}
    for row in rows:
        if parse_period_label(row.period_label) == wanted:
            groups.setdefault((row.tab_gid, row.tab_title, row.period_label), []).append(row)
    result = []
    for (gid, title, label), items in groups.items():
        serialized = [_serialize(r) for r in items]
        result.append(
            ProjectSummaryOut(
                tab_gid=gid, tab_title=title, period_label=label, rows=len(items),
                jira_rows=sum(1 for r in items if r.row_key.startswith("jira:")),
                totals=compute_totals([{**x.values, **x.computed} for x in serialized]),
            )
        )
    return sorted(result, key=lambda r: r.tab_title)


@router.get("/{tab_gid}", response_model=ProjectTableOut)
async def get_table(
    tab_gid: int,
    period_label: str | None = None,
    period: date | None = None,   # любой день месяца: открыть блок этого месяца (если не задана точная метка)
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    rows = (
        await db.execute(
            select(OutsourceProjectRow)
            .where(OutsourceProjectRow.tab_gid == tab_gid)
            .order_by(OutsourceProjectRow.position)
        )
    ).scalars().all()
    if not rows:
        raise HTTPException(status_code=404, detail="Таблица проекта ещё не синхронизирована")

    # метки месяцев: сначала те, что сейчас есть в таблице, затем архивные
    labels: list[str] = []
    for row in sorted(rows, key=lambda r: (r.missing_in_sheet, r.position)):
        if row.period_label not in labels:
            labels.append(row.period_label)
    month_found: bool | None = None
    if period_label in labels:
        selected = period_label
    elif period is not None:
        wanted = period.replace(day=1)
        matching = [label for label in labels if parse_period_label(label) == wanted]
        month_found = bool(matching)
        selected = matching[0] if matching else labels[0]
    else:
        selected = labels[0]
    block = [r for r in rows if r.period_label == selected]

    # часы из Jira: ключи проектов вкладки, привязка людей, часы за месяц блока
    keys, employees = await load_jira_context(db, tab_gid)
    period = parse_period_label(selected)
    jira_info = None
    hours: dict = {}
    employee_names = {e['id']: e['full_name'] for e in employees}
    if await auto_link_rows(db, block, employees):
        await db.commit()
    if keys:
        hours = await load_hours(db, keys, {period} if period else set())
        total = sum(v for (_, pr), v in hours.items() if pr == period) if period else None
        jira_info = {
            'period': period.isoformat() if period else None,
            'project_keys': sorted(keys),
            'base_url': get_settings().jira_base_url.rstrip('/'),
            'total_hours': round(total, 2) if total is not None and hours else None,
            'field': JIRA_FIELD,
        }
    developers = await load_developers(db)
    monthly = await load_monthly_staff_rates(db)
    emp_by_id = {e['id']: e for e in employees}
    title = rows[0].tab_title
    serialized = [
        _serialize(
            r, employee_names, hours, period,
            developer=resolve_developer(r.person_name, emp_by_id.get(r.employee_id), title, developers),
            rate_info=monthly.get((emp_by_id.get(r.employee_id) or {}).get('jira_staff_key')),
        )
        for r in block
    ]
    totals = compute_totals([{**s.values, **s.computed} for s in serialized])

    # сверка «в целом»: итоги при значениях таблицы бухгалтера и при значениях Jira
    sheet_totals = None
    sheet_inputs = [
        {f: (r.sheet_values or {}).get(f) for f in INPUT_FIELDS} for r in block if r.sheet_values
    ]
    if sheet_inputs:
        sheet_totals = alt_totals(sheet_inputs)
    jira_totals = None
    if keys:
        jira_inputs = []
        for s_row in serialized:
            inputs = dict(s_row.values)
            if s_row.jira_hours is not None:
                inputs[JIRA_FIELD] = s_row.jira_hours
            if s_row.jira_rate is not None:
                inputs["cost_rate"] = s_row.jira_rate
            jira_inputs.append(inputs)
        jira_totals = alt_totals(jira_inputs)
    seen = [r.last_seen_at for r in rows if r.last_seen_at]
    return ProjectTableOut(
        tab_gid=tab_gid,
        tab_title=rows[0].tab_title,
        period_labels=labels,
        period_label=selected,
        rows=serialized,
        totals=totals,
        last_synced_at=max(seen) if seen else None,
        jira=jira_info,
        sheet_totals=sheet_totals,
        jira_totals=jira_totals,
        month_found=month_found,
    )


@router.patch("/rows/{row_id}", response_model=ProjectRowOut)
async def patch_row(
    row_id: uuid.UUID,
    body: RowPatch,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    row = await db.get(OutsourceProjectRow, row_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Строка не найдена")
    changes = body.model_dump(exclude_unset=True)
    unknown = set(changes) - set(EDITABLE_FIELDS)
    if unknown:
        raise HTTPException(status_code=422, detail=f"Поле не редактируется: {', '.join(sorted(unknown))}")

    edited = set(row.edited_fields or [])
    now = datetime.utcnow()
    actor = getattr(user, "email", None) or "user"
    for name, new in changes.items():
        if name in ("person_name", "role"):
            new = (new or "").strip() or None
        old = getattr(row, name)
        old_cmp = float(old) if old is not None and name in INPUT_FIELDS else old
        if old_cmp == new:
            continue
        setattr(row, name, new)
        edited.add(name)
        if name in HISTORY_FIELDS:
            db.add(
                OutsourceProjectRowHistory(
                    row_id=row.id, changed_at=now, changed_by=actor, field=name,
                    old_value=None if old is None else str(old),
                    new_value=None if new is None else str(new),
                    period_label=row.period_label,
                )
            )
    row.edited_fields = sorted(edited)
    row.updated_at = now
    await db.commit()
    await db.refresh(row)
    return _serialize(row)


@router.post("/rows/{row_id}/resolve", response_model=ProjectRowOut)
async def resolve_discrepancy(
    row_id: uuid.UUID,
    body: AcceptRequest,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Расхождение с таблицей: принять значение таблицы (правка снимается) или
    оставить своё (напоминание не показывается, пока значение в таблице не изменится)."""
    row = await db.get(OutsourceProjectRow, row_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Строка не найдена")
    if body.field not in EDITABLE_FIELDS:
        raise HTTPException(status_code=422, detail="Неизвестное поле")
    sheet = (row.sheet_values or {}).get(body.field)
    edited = set(row.edited_fields or [])
    now = datetime.utcnow()
    if body.keep_mine:
        acked = dict(row.acked_values or {})
        acked[body.field] = sheet
        row.acked_values = acked
    else:
        old = getattr(row, body.field)
        setattr(row, body.field, sheet)
        edited.discard(body.field)
        row.edited_fields = sorted(edited)
        if body.field in HISTORY_FIELDS and str(old) != str(sheet):
            db.add(
                OutsourceProjectRowHistory(
                    row_id=row.id, changed_at=now, changed_by=getattr(user, "email", None) or "user",
                    field=body.field,
                    old_value=None if old is None else str(old),
                    new_value=None if sheet is None else str(sheet),
                    period_label=row.period_label,
                )
            )
    row.updated_at = now
    await db.commit()
    await db.refresh(row)
    return _serialize(row)


@router.get("/rows/{row_id}/history", response_model=list[HistoryOut])
async def row_history(row_id: uuid.UUID, db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    result = await db.execute(
        select(OutsourceProjectRowHistory)
        .where(OutsourceProjectRowHistory.row_id == row_id)
        .order_by(OutsourceProjectRowHistory.changed_at.desc())
    )
    return [
        HistoryOut(
            changed_at=h.changed_at, changed_by=h.changed_by, field=h.field,
            old_value=h.old_value, new_value=h.new_value, period_label=h.period_label,
        )
        for h in result.scalars().all()
    ]


class EmployeeLink(BaseModel):
    employee_id: uuid.UUID | None


@router.put("/rows/{row_id}/employee", response_model=ProjectRowOut)
async def set_row_employee(
    row_id: uuid.UUID,
    body: EmployeeLink,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """Ручная привязка строки к сотруднику (чьи часы из Jira идут в строку); null — снять."""
    row = await db.get(OutsourceProjectRow, row_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Строка не найдена")
    if body.employee_id is not None and await db.get(Employee, body.employee_id) is None:
        raise HTTPException(status_code=422, detail="Сотрудник не найден")
    row.employee_id = body.employee_id
    row.employee_link_source = "manual" if body.employee_id else None
    row.updated_at = datetime.utcnow()
    keys, employees = await load_jira_context(db, row.tab_gid)
    period = parse_period_label(row.period_label)
    hours = await load_hours(db, keys, {period} if period else set())
    # сразу подтягиваем часы и ставку из Jira в пустые ячейки строки
    developers = await load_developers(db)
    developer = resolve_developer(row.person_name, {e["id"]: e for e in employees}.get(row.employee_id), row.tab_title, developers)
    if row.employee_id is not None:
        fill_row_from_jira(row, hours, developer, period, datetime.utcnow(), OutsourceProjectRowHistory, db)
    await db.commit()
    await db.refresh(row)
    return _serialize(row, {e["id"]: e["full_name"] for e in employees}, hours, period, developer=developer)


class AcceptAllRequest(BaseModel):
    prefer: Literal["sheet", "jira"]      # кому верить, когда оба значения непустые и различаются
    tab_gid: int | None = None            # не задан — все проекты
    period_label: str | None = None       # не задан — все месяцы
    dry_run: bool = False                 # только посчитать


@router.post("/accept-all")
async def accept_all(body: AcceptAllRequest, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """«Принять все расхождения»: перезаписать из таблицы или из Jira; где в одном месте пусто —
    брать из того, где не пусто."""
    return await accept_all_discrepancies(
        db, body.prefer, body.tab_gid, body.period_label,
        user_email=getattr(user, "email", None), dry_run=body.dry_run,
    )


@router.post("/{tab_gid}/import")
async def import_table(
    tab_gid: int,
    url: str | None = Form(None),
    sheet: str | None = Form(None),
    dry_run: bool = Form(False),
    file: UploadFile | None = File(None),
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """Импорт таблицы проекта из Google Таблицы по ссылке или из файла (.xlsx / .csv). `dry_run` — показать,
    что изменится, ничего не записывая. Строки получают пометку «импорт»; обычный синк их не трогает."""
    from app.services.outsource_projects import sync_project_tab
    from app.services.table_import import (
        ImportError_, grids_from_file, mark_as_import, pick_parsed, read_google_grids,
    )

    title = (
        await db.execute(select(OutsourceProjectRow.tab_title).where(OutsourceProjectRow.tab_gid == tab_gid).limit(1))
    ).scalar_one_or_none()
    if title is None:
        raise HTTPException(status_code=404, detail="Таблица проекта ещё не синхронизирована")
    try:
        if file is not None and file.filename:
            grids = grids_from_file(file.filename, await file.read())
        elif url and url.strip():
            grids = await read_google_grids(url.strip(), sheet, title)
        else:
            raise ImportError_("Укажите ссылку на Google Таблицу или приложите файл.")
        sheet_title, parsed = pick_parsed(grids, title, sheet)
    except ImportError_ as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    parsed = mark_as_import(parsed)
    stats = await sync_project_tab(db, tab_gid, title, parsed, partial=True, commit=not dry_run)
    if dry_run:
        await db.rollback()
    else:
        await apply_jira_hours(db, tab_gid)
    labels = list(dict.fromkeys(p.period_label for p in parsed))
    return {"sheet": sheet_title, "rows": len(parsed), "periods": labels, "dry_run": dry_run, **stats}


@router.post("/apply-jira-hours")
async def apply_hours_all(db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    """«Обновить из Jira» по всем проектам: заполнить пустые часы/ставки, создать месяцы и
    людей из Jira, обновить часы строк из Jira."""
    return await apply_jira_hours(db, None)


@router.post("/{tab_gid}/apply-jira-hours")
async def apply_hours(tab_gid: int, db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    """Заполнить пустые «Факт → Расход (ч)» часами из Jira по привязанным строкам."""
    return await apply_jira_hours(db, tab_gid)


class JiraLinkOut(BaseModel):
    jira_project_key: str
    tab_gid: int


@router.get("/jira-links/all", response_model=list[JiraLinkOut])
async def list_jira_links(db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    rows = (await db.execute(select(JiraProjectLink).order_by(JiraProjectLink.jira_project_key))).scalars().all()
    return [JiraLinkOut(jira_project_key=r.jira_project_key, tab_gid=r.tab_gid) for r in rows]


class JiraLinkIn(BaseModel):
    tab_gid: int


@router.put("/jira-links/{jira_project_key}", response_model=JiraLinkOut)
async def put_jira_link(
    jira_project_key: str,
    body: JiraLinkIn,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    key = jira_project_key.strip().upper()
    row = await db.get(JiraProjectLink, key)
    if row is None:
        row = JiraProjectLink(jira_project_key=key, tab_gid=body.tab_gid)
        db.add(row)
    else:
        row.tab_gid = body.tab_gid
        row.updated_at = datetime.utcnow()
    await db.commit()
    return JiraLinkOut(jira_project_key=key, tab_gid=body.tab_gid)


@router.delete("/jira-links/{jira_project_key}")
async def delete_jira_link(jira_project_key: str, db: AsyncSession = Depends(get_db), _=Depends(require_admin)):
    row = await db.get(JiraProjectLink, jira_project_key.strip().upper())
    if row is not None:
        await db.delete(row)
        await db.commit()
    return {"ok": True}

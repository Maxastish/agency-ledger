"""Ручной триггер пересинхронизации часов из Jira + статус последней синхронизации."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user, require_admin
from app.background import spawn
from app.db.database import get_db
from app.models import Employee, JiraWorklogDaily, JiraWorklogSync, PayrollEntry

router = APIRouter(prefix="/api/jira-sync", tags=["jira-sync"])


class JiraSyncRunOut(BaseModel):
    started_at: datetime
    finished_at: datetime
    touched: int
    success: int
    errors: int
    payroll_created: int
    payroll_updated: int
    payroll_skipped: int

    class Config:
        from_attributes = True


class JiraSyncErrorOut(BaseModel):
    at: datetime
    message: str


class JiraSyncStatus(BaseModel):
    configured: bool
    last_synced_at: datetime | None
    last_run: JiraSyncRunOut | None
    last_error: JiraSyncErrorOut | None = None  # последний сбой прогона; сбрасывается успешным


class WorklogDetail(BaseModel):
    jira_issue_key: str
    jira_project_key: str
    issue_summary: str | None = None
    hours: float
    synced_at: datetime

    class Config:
        from_attributes = True


class HoursSummaryOut(BaseModel):
    employee_id: uuid.UUID
    employee_name: str
    period: date
    total_hours: float
    last_synced_at: datetime
    payroll_entry_id: uuid.UUID | None
    payroll_status: str | None


class DailyHoursOut(BaseModel):
    employee_id: uuid.UUID
    employee_name: str
    work_date: date
    hours: float


class HoursLogEntry(BaseModel):
    work_date: date
    issue_key: str
    issue_summary: str | None = None
    project_key: str
    hours: float


class BackfillDailyRequest(BaseModel):
    periods: list[date]


@router.get("/status", response_model=JiraSyncStatus)
async def sync_status(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    from app.services.jira_client import get_sync_status

    return await get_sync_status(db)


@router.get("/worklogs", response_model=list[WorklogDetail])
async def worklog_details(
    employee_id: uuid.UUID,
    period: date,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """Детализация часов по issue за период — для карточки начисления почасового сотрудника."""
    result = await db.execute(
        select(JiraWorklogSync)
        .where(JiraWorklogSync.employee_id == employee_id, JiraWorklogSync.period == period)
        .order_by(JiraWorklogSync.jira_issue_key)
    )
    return result.scalars().all()


@router.get("/hours-summary", response_model=list[HoursSummaryOut])
async def hours_summary(
    employee_id: uuid.UUID | None = None,
    period: date | None = None,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """Сведённые часы по сотруднику/периоду из jira_worklog_sync — видны
    независимо от того, создано ли по ним начисление (в отличие от
    /worklogs, который живёт внутри карточки уже существующего начисления).
    Показывает, есть ли по этой паре employee/period payroll_entries и в
    каком он статусе, чтобы не листать каждого сотрудника отдельно."""
    query = (
        select(
            JiraWorklogSync.employee_id,
            Employee.full_name,
            JiraWorklogSync.period,
            func.sum(JiraWorklogSync.hours).label("total_hours"),
            func.max(JiraWorklogSync.synced_at).label("last_synced_at"),
        )
        .join(Employee, Employee.id == JiraWorklogSync.employee_id)
        .group_by(JiraWorklogSync.employee_id, Employee.full_name, JiraWorklogSync.period)
        .order_by(JiraWorklogSync.period.desc(), Employee.full_name)
    )
    if employee_id:
        query = query.where(JiraWorklogSync.employee_id == employee_id)
    if period:
        query = query.where(JiraWorklogSync.period == period)
    rows = (await db.execute(query)).all()

    if not rows:
        return []

    pair_keys = {(r.employee_id, r.period) for r in rows}
    payroll_result = await db.execute(
        select(PayrollEntry).where(
            PayrollEntry.employee_id.in_({p[0] for p in pair_keys}),
            PayrollEntry.period.in_({p[1] for p in pair_keys}),
        )
    )
    payroll_by_pair = {(pe.employee_id, pe.period): pe for pe in payroll_result.scalars().all()}

    out: list[HoursSummaryOut] = []
    for r in rows:
        entry = payroll_by_pair.get((r.employee_id, r.period))
        out.append(
            HoursSummaryOut(
                employee_id=r.employee_id,
                employee_name=r.full_name,
                period=r.period,
                total_hours=float(r.total_hours),
                last_synced_at=r.last_synced_at,
                payroll_entry_id=entry.id if entry else None,
                payroll_status=entry.status if entry else None,
            )
        )
    return out


@router.get("/hours-grid", response_model=list[DailyHoursOut])
async def hours_grid(
    period: date,
    employee_id: uuid.UUID | None = None,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """Часы по сотруднику/дню за месяц — плоский список, фронт сам собирает
    грид «сотрудник × день» (см. переключатель «По дням» на странице «Часы
    из Jira»). period — любая дата внутри нужного месяца."""
    month_start = period.replace(day=1)
    next_month = (month_start.replace(day=28) + timedelta(days=4)).replace(day=1)

    query = (
        select(
            JiraWorklogDaily.employee_id,
            Employee.full_name,
            JiraWorklogDaily.work_date,
            func.sum(JiraWorklogDaily.hours).label("hours"),
        )
        .join(Employee, Employee.id == JiraWorklogDaily.employee_id)
        .where(JiraWorklogDaily.work_date >= month_start, JiraWorklogDaily.work_date < next_month)
        .group_by(JiraWorklogDaily.employee_id, Employee.full_name, JiraWorklogDaily.work_date)
        .order_by(Employee.full_name, JiraWorklogDaily.work_date)
    )
    if employee_id:
        query = query.where(JiraWorklogDaily.employee_id == employee_id)
    rows = (await db.execute(query)).all()
    return [
        DailyHoursOut(employee_id=r.employee_id, employee_name=r.full_name, work_date=r.work_date, hours=float(r.hours))
        for r in rows
    ]


@router.get("/hours-log", response_model=list[HoursLogEntry])
async def hours_log(
    employee_id: uuid.UUID,
    period: date,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """Часы сотрудника за месяц списком «дата — задача — часы» (из дневной разбивки). period — любая дата месяца."""
    from app.services.statements import employee_entries

    return await employee_entries(db, employee_id, period)


@router.get("/hours-log/export")
async def hours_log_export(
    employee_id: uuid.UUID,
    period: date,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """Список «дата — задача — часы» за месяц в Excel — один лист, как на экране (#69)."""
    from app.services import statement_export as export
    from app.services.statements import employee_entries

    employee = await db.get(Employee, employee_id)
    if employee is None:
        raise HTTPException(404, "Сотрудник не найден")
    entries = await employee_entries(db, employee_id, period)
    if not entries:
        raise HTTPException(404, "За этот месяц у сотрудника нет дневных часов из Jira")
    data = {
        "employee_id": employee.id, "full_name": employee.full_name, "email": employee.email,
        "period": period.replace(day=1), "entries": entries,
    }
    media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(
        content=export.entries_xlsx(data), media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{export.entries_file_stem(data)}.xlsx"'},
    )


@router.post("/backfill-daily")
async def backfill_daily(
    body: BackfillDailyRequest,
    _=Depends(require_admin),
):
    """Дозаполняет дневную разбивку часов для периодов, засинканных до того,
    как появился грид «по дням» (например, август/сентябрь 2026) — по уже
    известным парам сотрудник/issue из jira_worklog_sync, без полного
    повторного обхода Jira. Может занять несколько минут — в фоне."""
    from app.services.jira_client import backfill_daily_hours

    spawn(backfill_daily_hours(body.periods), name="jira-sync/backfill-daily")
    return {"ok": True, "message": "Бэкфилл запущен в фоне"}


@router.post("/run")
async def trigger_sync(since: date | None = None, _=Depends(require_admin)):
    """Ручной запуск. `since=YYYY-MM-DD` — перечитать все worklog, изменённые с этой даты
    (например, после того как часы деактивированных сотрудников стали учитываться)."""
    from app.services.jira_client import run_nightly_sync

    start = datetime(since.year, since.month, since.day) if since else None
    spawn(run_nightly_sync(start), name="jira-sync/manual")
    return {"ok": True, "message": "Синхронизация запущена в фоне"}


@router.post("/import-employees")
async def import_employees(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    """Заводит Employee по реальным авторам worklog'ов за последние 90 дней
    (email + имя как в Jira). Синхронно — результат (created/skipped) нужен
    сразу, а не в фоне, см. app/services/jira_client.py."""
    from app.services.jira_client import import_employees_from_worklog_authors

    return await import_employees_from_worklog_authors(db)

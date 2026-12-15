"""Начисления по периодам: ЗП/аванс/премия/депремирование, расчёт net/gross."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db.database import get_db
from app.models import Employee, EmploymentPeriod, PayrollEntry
from app.services.department_payroll import build_department_groups
from app.services.payroll_calc import calculate_gross_net, resolve_base_amount

router = APIRouter(prefix="/api/payroll-entries", tags=["payroll-entries"])

EMPLOYMENT_TYPE_LABELS = {
    "ip": "ИП",
    "self_employed": "Самозанятый",
    "labor_contract": "Трудовой договор",
    "gph": "ГПХ",
}
RATE_TYPE_LABELS = {"hourly": "Почасовая", "monthly": "Оклад"}

GoalStatus = Literal["done", "not_done"]


class PayrollEntryCreate(BaseModel):
    employee_id: uuid.UUID
    period: date
    base_amount: float | None = None  # не задано — считается по ставке/часам автоматически
    advance_amount: float = 0
    bonus_amount: float = 0
    penalty_amount: float = 0
    hours_worked: float | None = None
    kpi_text: str | None = None
    kpi_status: GoalStatus | None = None
    bonus_reason: str | None = None
    bonus_status: GoalStatus | None = None
    penalty_reason: str | None = None
    penalty_status: GoalStatus | None = None

    @field_validator("period")
    @classmethod
    def _normalize_period(cls, v: date) -> date:
        return v.replace(day=1)


class PayrollEntryUpdate(BaseModel):
    base_amount: float | None = None
    advance_amount: float | None = None
    bonus_amount: float | None = None
    penalty_amount: float | None = None
    hours_worked: float | None = None
    kpi_text: str | None = None
    kpi_status: GoalStatus | None = None
    bonus_reason: str | None = None
    bonus_status: GoalStatus | None = None
    penalty_reason: str | None = None
    penalty_status: GoalStatus | None = None


class PayrollEntryOut(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    period: date
    base_amount: float
    advance_amount: float
    bonus_amount: float
    penalty_amount: float
    hours_worked: float | None
    gross_amount: float | None
    net_amount: float | None
    status: str
    source: str
    kpi_text: str | None
    kpi_status: str | None
    bonus_reason: str | None
    bonus_status: str | None
    penalty_reason: str | None
    penalty_status: str | None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


async def _get_entry_or_404(entry_id: uuid.UUID, db: AsyncSession) -> PayrollEntry:
    entry = await db.get(PayrollEntry, entry_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Начисление не найдено")
    return entry


async def _current_employment(db: AsyncSession, employee_id: uuid.UUID, period: date) -> EmploymentPeriod | None:
    result = await db.execute(
        select(EmploymentPeriod).where(
            EmploymentPeriod.employee_id == employee_id,
            EmploymentPeriod.effective_from <= period,
            (EmploymentPeriod.effective_to.is_(None)) | (EmploymentPeriod.effective_to >= period),
        )
    )
    return result.scalar_one_or_none()


@router.get("/", response_model=list[PayrollEntryOut])
async def list_payroll_entries(
    period: str | None = None,
    employee_id: uuid.UUID | None = None,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    query = select(PayrollEntry)
    if period:
        parts = period.split("-")
        parsed = date(int(parts[0]), int(parts[1]), 1) if len(parts) >= 2 else date.fromisoformat(period)
        query = query.where(PayrollEntry.period == parsed)
    if employee_id:
        query = query.where(PayrollEntry.employee_id == employee_id)
    result = await db.execute(query.order_by(PayrollEntry.period.desc()))
    return result.scalars().all()


class DepartmentEmployeeOut(BaseModel):
    employee_id: uuid.UUID
    full_name: str
    gross_amount: float
    net_amount: float | None
    status: str
    has_payroll: bool = True   # False — сотрудник в отделе, но начисления за месяц нет
    has_rate: bool = False     # есть ли действующая ставка на месяц (подсказка «почему нет»)


class DepartmentPayrollOut(BaseModel):
    department: str | None  # None — у сотрудников без отдела
    gross_amount: float
    net_amount: float | None  # None, если хотя бы у одного сотрудника net ещё не рассчитан
    employees_total: int = 0           # активные сотрудники отдела (+ те, у кого есть начисление)
    employees_with_payroll: int = 0    # у скольких из них есть начисление за месяц
    employees: list[DepartmentEmployeeOut]


@router.get("/by-department", response_model=list[DepartmentPayrollOut])
async def payroll_by_department(
    period: date,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """Начисления за месяц, сгруппированные по отделу сотрудника — для колонки
    «по начислениям» в P&L компании: сумма по отделу + кто из сотрудников из чего
    её составляет. Сумма — gross (начислено до налога); net отдаётся рядом."""
    period = period.replace(day=1)
    entry_rows = (
        await db.execute(
            select(PayrollEntry, Employee)
            .join(Employee, Employee.id == PayrollEntry.employee_id)
            .where(PayrollEntry.period == period)
        )
    ).all()
    active = (await db.execute(select(Employee).where(Employee.is_active.is_(True)))).scalars().all()

    # у кого есть действующая ставка на месяц — чтобы объяснить «нет начисления»
    month_end = (period.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    employee_ids = {e.id for e in active} | {emp.id for _, emp in entry_rows}
    rate_ids: set = set()
    if employee_ids:
        rates = await db.execute(
            select(EmploymentPeriod.employee_id).where(
                EmploymentPeriod.employee_id.in_(employee_ids),
                EmploymentPeriod.effective_from <= month_end,
                (EmploymentPeriod.effective_to.is_(None)) | (EmploymentPeriod.effective_to >= period),
            )
        )
        rate_ids = {row[0] for row in rates.all()}

    groups = build_department_groups(
        entries=[
            {
                "employee_id": emp.id,
                "full_name": emp.full_name,
                "department": emp.department,
                "gross_amount": float(entry.gross_amount or 0),
                "net_amount": float(entry.net_amount) if entry.net_amount is not None else None,
                "status": entry.status,
            }
            for entry, emp in entry_rows
        ],
        employees=[
            {"employee_id": e.id, "full_name": e.full_name, "department": e.department} for e in active
        ],
        rate_employee_ids=rate_ids,
    )
    return [
        DepartmentPayrollOut(
            department=g["department"],
            gross_amount=g["gross_amount"],
            net_amount=g["net_amount"],
            employees_total=g["employees_total"],
            employees_with_payroll=g["employees_with_payroll"],
            employees=[
                DepartmentEmployeeOut(
                    employee_id=m["employee_id"],
                    full_name=m["full_name"],
                    gross_amount=m["gross_amount"],
                    net_amount=m["net_amount"],
                    status=m["status"],
                    has_payroll=m["has_payroll"],
                    has_rate=m["has_rate"],
                )
                for m in g["employees"]
            ],
        )
        for g in groups
    ]


@router.get("/export")
async def export_payroll_entries(
    period: date,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """CSV-реестр начислений за период, сгруппированный по форме занятости —
    для выгрузки на оплату (запрос коллеги по автоматизации управленки:
    «выгрузка реестров физ лиц ЗП+аванс+премии, СЗ, ИП»)."""
    period = period.replace(day=1)
    result = await db.execute(
        select(PayrollEntry, Employee)
        .join(Employee, Employee.id == PayrollEntry.employee_id)
        .where(PayrollEntry.period == period)
    )
    rows = result.all()

    rows_with_type = []
    for entry, employee in rows:
        employment = await _current_employment(db, entry.employee_id, entry.period)
        rows_with_type.append((employment, entry, employee))
    rows_with_type.sort(key=lambda t: ((t[0].employment_type if t[0] else ""), t[2].full_name))

    buffer = io.StringIO()
    buffer.write("﻿")  # BOM — чтобы Excel на Windows правильно определил UTF-8 с кириллицей
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(
        ["ФИО", "Email", "Форма занятости", "Тип ставки", "База", "Аванс", "Премия", "Депремирование", "Gross", "Net", "Статус"]
    )
    for employment, entry, employee in rows_with_type:
        writer.writerow(
            [
                employee.full_name,
                employee.email or "",
                EMPLOYMENT_TYPE_LABELS.get(employment.employment_type if employment else None, "— ставка не задана"),
                RATE_TYPE_LABELS.get(employment.rate_type if employment else None, ""),
                entry.base_amount,
                entry.advance_amount,
                entry.bonus_amount,
                entry.penalty_amount,
                entry.gross_amount if entry.gross_amount is not None else "",
                entry.net_amount if entry.net_amount is not None else "",
                "Подтверждено" if entry.status == "confirmed" else "Черновик",
            ]
        )

    filename = f"registry_{period.isoformat()}.csv"
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/", response_model=PayrollEntryOut, status_code=201)
async def create_payroll_entry(
    body: PayrollEntryCreate,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    if not await db.get(Employee, body.employee_id):
        raise HTTPException(status_code=404, detail="Сотрудник не найден")

    employment = await _current_employment(db, body.employee_id, body.period)

    base_amount = resolve_base_amount(employment, body.hours_worked, body.base_amount)

    gross, net = await calculate_gross_net(
        db, employment.employment_type if employment else None, base_amount, body.bonus_amount, body.penalty_amount
    )

    entry = PayrollEntry(
        employee_id=body.employee_id,
        period=body.period,
        base_amount=base_amount,
        advance_amount=body.advance_amount,
        bonus_amount=body.bonus_amount,
        penalty_amount=body.penalty_amount,
        hours_worked=body.hours_worked,
        gross_amount=gross,
        net_amount=net,
        status="draft",
        source="manual",
        kpi_text=body.kpi_text,
        kpi_status=body.kpi_status,
        bonus_reason=body.bonus_reason,
        bonus_status=body.bonus_status,
        penalty_reason=body.penalty_reason,
        penalty_status=body.penalty_status,
    )
    db.add(entry)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Начисление за этот период у сотрудника уже существует")
    await db.refresh(entry)
    return entry


@router.patch("/{entry_id}", response_model=PayrollEntryOut)
async def update_payroll_entry(
    entry_id: uuid.UUID,
    body: PayrollEntryUpdate,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    entry = await _get_entry_or_404(entry_id, db)
    if entry.status == "confirmed":
        raise HTTPException(status_code=409, detail="Начисление подтверждено — сначала снимите подтверждение")

    for field in (
        "base_amount", "advance_amount", "bonus_amount", "penalty_amount", "hours_worked",
        "kpi_text", "kpi_status", "bonus_reason", "bonus_status", "penalty_reason", "penalty_status",
    ):
        value = getattr(body, field)
        if value is not None:
            setattr(entry, field, value)

    employment = await _current_employment(db, entry.employee_id, entry.period)
    gross, net = await calculate_gross_net(
        db,
        employment.employment_type if employment else None,
        float(entry.base_amount),
        float(entry.bonus_amount),
        float(entry.penalty_amount),
    )
    entry.gross_amount = gross
    entry.net_amount = net
    entry.updated_at = datetime.utcnow()

    await db.commit()
    await db.refresh(entry)
    return entry


@router.post("/{entry_id}/confirm", response_model=PayrollEntryOut)
async def confirm_payroll_entry(
    entry_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    entry = await _get_entry_or_404(entry_id, db)
    if entry.net_amount is None:
        raise HTTPException(
            status_code=400,
            detail="Не задана налоговая ставка для формы занятости этого сотрудника — net не рассчитан",
        )
    entry.status = "confirmed"
    await db.commit()
    await db.refresh(entry)
    return entry


@router.post("/{entry_id}/unconfirm", response_model=PayrollEntryOut)
async def unconfirm_payroll_entry(
    entry_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    entry = await _get_entry_or_404(entry_id, db)
    entry.status = "draft"
    await db.commit()
    await db.refresh(entry)
    return entry


@router.delete("/{entry_id}", status_code=204)
async def delete_payroll_entry(
    entry_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    entry = await _get_entry_or_404(entry_id, db)
    if entry.status == "confirmed":
        raise HTTPException(status_code=409, detail="Нельзя удалить подтверждённое начисление")
    await db.delete(entry)
    await db.commit()

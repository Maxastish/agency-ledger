"""Отсутствия сотрудников: отпуск / отгул / больничный (ручной учёт, #25).

Читают и ведут admin и accountant. Работает как справка для сверки часов с нормой:
пересчёта начислений не делает."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db.database import get_db
from app.models import Employee, EmployeeAbsence

router = APIRouter(prefix="/api/absences", tags=["absences"])

Kind = Literal["vacation", "day_off", "sick"]


class AbsenceCreate(BaseModel):
    employee_id: uuid.UUID
    kind: Kind
    date_from: date
    date_to: date
    comment: str | None = None

    @model_validator(mode="after")
    def _check_dates(self):
        if self.date_to < self.date_from:
            raise ValueError("date_to не может быть раньше date_from")
        return self


class AbsenceUpdate(BaseModel):
    kind: Kind | None = None
    date_from: date | None = None
    date_to: date | None = None
    comment: str | None = None


class AbsenceOut(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    kind: str
    date_from: date
    date_to: date
    days: int
    comment: str | None
    jira_issue_key: str | None
    created_at: datetime


def _out(a: EmployeeAbsence) -> AbsenceOut:
    return AbsenceOut(
        id=a.id, employee_id=a.employee_id, kind=a.kind, date_from=a.date_from, date_to=a.date_to,
        days=(a.date_to - a.date_from).days + 1, comment=a.comment, jira_issue_key=a.jira_issue_key,
        created_at=a.created_at,
    )


@router.get("/", response_model=list[AbsenceOut])
async def list_absences(
    employee_id: uuid.UUID | None = None,
    period: date | None = None,  # любой день месяца: отсутствия, пересекающие этот месяц
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    query = select(EmployeeAbsence).order_by(EmployeeAbsence.date_from.desc())
    if employee_id:
        query = query.where(EmployeeAbsence.employee_id == employee_id)
    if period:
        start = period.replace(day=1)
        end = (start.replace(year=start.year + 1, month=1) if start.month == 12 else start.replace(month=start.month + 1))
        query = query.where(EmployeeAbsence.date_from < end, EmployeeAbsence.date_to >= start)
    return [_out(a) for a in (await db.execute(query)).scalars().all()]


@router.post("/", response_model=AbsenceOut, status_code=201)
async def create_absence(body: AbsenceCreate, db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    if not await db.get(Employee, body.employee_id):
        raise HTTPException(status_code=404, detail="Сотрудник не найден")
    absence = EmployeeAbsence(**body.model_dump())
    db.add(absence)
    await db.commit()
    await db.refresh(absence)
    return _out(absence)


@router.patch("/{absence_id}", response_model=AbsenceOut)
async def update_absence(
    absence_id: uuid.UUID, body: AbsenceUpdate, db: AsyncSession = Depends(get_db), _=Depends(get_current_user)
):
    absence = await db.get(EmployeeAbsence, absence_id)
    if not absence:
        raise HTTPException(status_code=404, detail="Отсутствие не найдено")
    for field in body.model_fields_set:
        value = getattr(body, field)
        if value is None and field != "comment":
            continue
        setattr(absence, field, value)
    if absence.date_to < absence.date_from:
        raise HTTPException(status_code=400, detail="date_to не может быть раньше date_from")
    await db.commit()
    await db.refresh(absence)
    return _out(absence)


@router.delete("/{absence_id}", status_code=204)
async def delete_absence(absence_id: uuid.UUID, db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    absence = await db.get(EmployeeAbsence, absence_id)
    if not absence:
        raise HTTPException(status_code=404, detail="Отсутствие не найдено")
    await db.delete(absence)
    await db.commit()

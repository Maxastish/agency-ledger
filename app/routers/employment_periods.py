"""
Версии ставки/формы занятости по сотруднику (SCD-2).

Правило версионности из плана: новая запись закрывает предыдущую открытую
(`effective_to IS NULL`) автоматически по дню перед новым `effective_from`;
пересечения дат между периодами одного сотрудника запрещены.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db.database import get_db
from app.models import Employee, EmploymentPeriod

router = APIRouter(prefix="/api/employment-periods", tags=["employment-periods"])

EmploymentType = Literal["ip", "self_employed", "labor_contract", "gph"]
RateType = Literal["hourly", "monthly"]


class EmploymentPeriodCreate(BaseModel):
    employee_id: uuid.UUID
    effective_from: date
    effective_to: date | None = None
    employment_type: EmploymentType
    rate_type: RateType
    rate_amount: float
    rate_currency: str = "RUB"

    @model_validator(mode="after")
    def _check_dates(self):
        if self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("effective_to не может быть раньше effective_from")
        return self


class EmploymentPeriodUpdate(BaseModel):
    effective_from: date | None = None
    effective_to: date | None = None
    employment_type: EmploymentType | None = None
    rate_type: RateType | None = None
    rate_amount: float | None = None
    rate_currency: str | None = None


class EmploymentPeriodOut(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    effective_from: date
    effective_to: date | None
    employment_type: str
    rate_type: str
    rate_amount: float
    rate_currency: str
    created_at: datetime

    class Config:
        from_attributes = True


def _overlaps(a_from: date, a_to: date | None, b_from: date, b_to: date | None) -> bool:
    a_end = a_to or date.max
    b_end = b_to or date.max
    return a_from <= b_end and b_from <= a_end


async def _validate_no_overlap(
    db: AsyncSession,
    employee_id: uuid.UUID,
    effective_from: date,
    effective_to: date | None,
    exclude_id: uuid.UUID | None = None,
    allow_auto_close: bool = False,
) -> EmploymentPeriod | None:
    """Проверяет пересечения с уже существующими периодами сотрудника.

    Если `allow_auto_close` и пересекается ровно открытый период
    (effective_to IS NULL), который новый начинается позже его начала —
    возвращает его для автозакрытия вызывающим кодом вместо ошибки, это
    штатный сценарий "у сотрудника сменилась ставка". При редактировании
    существующего периода (`allow_auto_close=False`) любое пересечение —
    409: PATCH не должен неявно менять соседние периоды.
    """
    result = await db.execute(select(EmploymentPeriod).where(EmploymentPeriod.employee_id == employee_id))
    existing = [p for p in result.scalars().all() if p.id != exclude_id]

    auto_close: EmploymentPeriod | None = None
    for p in existing:
        if not _overlaps(effective_from, effective_to, p.effective_from, p.effective_to):
            continue
        if allow_auto_close and p.effective_to is None and effective_from > p.effective_from:
            auto_close = p
            continue
        raise HTTPException(
            status_code=409,
            detail=f"Пересечение с существующим периодом {p.effective_from} — {p.effective_to or 'текущее время'}",
        )
    return auto_close


@router.get("/{employee_id}", response_model=list[EmploymentPeriodOut])
async def list_periods(
    employee_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    if not await db.get(Employee, employee_id):
        raise HTTPException(status_code=404, detail="Сотрудник не найден")
    result = await db.execute(
        select(EmploymentPeriod)
        .where(EmploymentPeriod.employee_id == employee_id)
        .order_by(EmploymentPeriod.effective_from)
    )
    return result.scalars().all()


@router.post("/", response_model=EmploymentPeriodOut, status_code=201)
async def create_period(
    body: EmploymentPeriodCreate,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    if not await db.get(Employee, body.employee_id):
        raise HTTPException(status_code=404, detail="Сотрудник не найден")

    auto_close = await _validate_no_overlap(
        db, body.employee_id, body.effective_from, body.effective_to, allow_auto_close=True
    )
    if auto_close:
        auto_close.effective_to = body.effective_from - timedelta(days=1)

    period = EmploymentPeriod(**body.model_dump())
    db.add(period)
    await db.commit()
    await db.refresh(period)
    return period


@router.patch("/{period_id}", response_model=EmploymentPeriodOut)
async def update_period(
    period_id: uuid.UUID,
    body: EmploymentPeriodUpdate,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    period = await db.get(EmploymentPeriod, period_id)
    if not period:
        raise HTTPException(status_code=404, detail="Период не найден")

    new_from = body.effective_from or period.effective_from
    new_to = body.effective_to if "effective_to" in body.model_fields_set else period.effective_to
    if new_to and new_to < new_from:
        raise HTTPException(status_code=400, detail="effective_to не может быть раньше effective_from")

    await _validate_no_overlap(db, period.employee_id, new_from, new_to, exclude_id=period.id)

    for field in ("effective_from", "effective_to", "employment_type", "rate_type", "rate_amount", "rate_currency"):
        value = getattr(body, field)
        if field in body.model_fields_set:
            setattr(period, field, value)

    await db.commit()
    await db.refresh(period)
    return period


@router.delete("/{period_id}", status_code=204)
async def delete_period(
    period_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    period = await db.get(EmploymentPeriod, period_id)
    if not period:
        raise HTTPException(status_code=404, detail="Период не найден")
    await db.delete(period)
    await db.commit()

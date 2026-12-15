"""Налоговые ставки по формам занятости — заполняет бухгалтер/admin, не хардкод."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user, require_admin
from app.db.database import get_db
from app.models import TaxRule

router = APIRouter(prefix="/api/tax-rules", tags=["tax-rules"])

EmploymentType = Literal["ip", "self_employed", "labor_contract", "gph"]


class TaxRuleCreate(BaseModel):
    employment_type: EmploymentType
    tax_rate_pct: float
    description: str | None = None


class TaxRuleUpdate(BaseModel):
    tax_rate_pct: float | None = None
    description: str | None = None


class TaxRuleOut(BaseModel):
    id: uuid.UUID
    employment_type: str
    tax_rate_pct: float
    description: str | None
    updated_at: datetime

    class Config:
        from_attributes = True


@router.get("/", response_model=list[TaxRuleOut])
async def list_tax_rules(
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),  # бухгалтеру нужно видеть ставку, чтобы понимать net-расчёт; менять — только admin
):
    result = await db.execute(select(TaxRule).order_by(TaxRule.employment_type))
    return result.scalars().all()


@router.post("/", response_model=TaxRuleOut, status_code=201)
async def create_tax_rule(
    body: TaxRuleCreate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    rule = TaxRule(**body.model_dump())
    db.add(rule)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Ставка для этой формы занятости уже задана")
    await db.refresh(rule)
    return rule


@router.patch("/{rule_id}", response_model=TaxRuleOut)
async def update_tax_rule(
    rule_id: uuid.UUID,
    body: TaxRuleUpdate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    rule = await db.get(TaxRule, rule_id)
    if not rule:
        raise HTTPException(status_code=404, detail="Ставка не найдена")
    for field in ("tax_rate_pct", "description"):
        value = getattr(body, field)
        if field in body.model_fields_set:
            setattr(rule, field, value)
    rule.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(rule)
    return rule


@router.delete("/{rule_id}", status_code=204)
async def delete_tax_rule(
    rule_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    rule = await db.get(TaxRule, rule_id)
    if not rule:
        raise HTTPException(status_code=404, detail="Ставка не найдена")
    await db.delete(rule)
    await db.commit()

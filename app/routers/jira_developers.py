"""Разработчики и ставки из Jira (#38): список, фильтры, ручной синк.

Читают admin и accountant, синк запускает admin. Единицы «Cost By Contract» в Jira
не указаны — по распределению значений это ₽/час (отдаётся как `rate_unit` для подписи)."""

from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user, require_admin
from app.config import get_settings
from app.db.database import get_db
from app.models import JiraDeveloper, JiraStaff
from app.services.jira_developers import sync_developers

router = APIRouter(prefix="/api/jira-developers", tags=["jira-developers"])

RATE_UNIT = "₽/ч"  # предположение по распределению значений (1600–3000, медиана 2500)


class DeveloperOut(BaseModel):
    issue_key: str
    url: str
    full_name: str
    email: str | None
    role: str | None
    status: str
    status_group: str
    cost_by_contract: float | None
    currency: str | None
    period_start: date | None
    period_end: date | None
    project_key: str | None
    project_name: str | None
    assignee_name: str | None


class DevelopersOut(BaseModel):
    rate_unit: str
    total: int
    with_rate: int
    last_synced_at: datetime | None
    items: list[DeveloperOut]


def _url(key: str) -> str:
    return f"{get_settings().jira_base_url.rstrip('/')}/browse/{key}"


@router.get("/", response_model=DevelopersOut)
async def list_developers(
    status_group: str | None = None,
    q: str | None = None,
    only_with_rate: bool = False,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    total = (await db.execute(select(func.count()).select_from(JiraDeveloper))).scalar_one()
    with_rate = (
        await db.execute(select(func.count()).select_from(JiraDeveloper).where(JiraDeveloper.cost_by_contract.is_not(None)))
    ).scalar_one()
    last = (await db.execute(select(func.max(JiraDeveloper.synced_at)))).scalar_one_or_none()

    query = select(JiraDeveloper).order_by(JiraDeveloper.full_name, JiraDeveloper.issue_key)
    if status_group:
        query = query.where(JiraDeveloper.status_group == status_group)
    if only_with_rate:
        query = query.where(JiraDeveloper.cost_by_contract.is_not(None))
    rows = (await db.execute(query.limit(2000))).scalars().all()
    if q and q.strip():
        # поиск в Python: ILIKE по кириллице зависит от локали БД
        needle = q.strip().casefold()
        rows = [
            r for r in rows
            if needle in " ".join(
                filter(None, [r.full_name, r.email, r.project_name, r.issue_key])
            ).casefold()
        ]
    return DevelopersOut(
        rate_unit=RATE_UNIT,
        total=total,
        with_rate=with_rate,
        last_synced_at=last,
        items=[
            DeveloperOut(
                issue_key=r.issue_key, url=_url(r.issue_key), full_name=r.full_name, email=r.email, role=r.role,
                status=r.status, status_group=r.status_group,
                cost_by_contract=float(r.cost_by_contract) if r.cost_by_contract is not None else None,
                currency=r.currency, period_start=r.period_start, period_end=r.period_end,
                project_key=r.project_key, project_name=r.project_name, assignee_name=r.assignee_name,
            )
            for r in rows
        ],
    )


@router.post("/sync")
async def sync(_=Depends(require_admin)):
    """Синхронный запуск (десятки секунд): все задачи Developer перечитываются целиком."""
    try:
        result = await sync_developers()
    except Exception as exc:  # noqa: BLE001
        from app.services.jira_client import explain_jira_error

        raise HTTPException(status_code=502, detail=explain_jira_error(exc))
    if result.get("skipped"):
        raise HTTPException(status_code=503, detail="Токен Jira не настроен")
    return result


class StaffOut(BaseModel):
    issue_key: str
    url: str
    full_name: str
    email: str | None
    position: str | None
    department: str | None
    contract_format: str | None
    rate_raw: str | None
    rate_amount: float | None
    rate_unit: str | None
    payment_date: str | None
    manager_name: str | None
    status: str
    status_group: str


class StaffListOut(BaseModel):
    total: int
    with_rate: int
    last_synced_at: datetime | None
    items: list[StaffOut]


@router.get("/staff", response_model=StaffListOut)
async def list_staff(
    status_group: str | None = None,
    q: str | None = None,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """Штат из Jira (карточки «Сотрудник»): должность, отдел, формат договора, ставка."""
    total = (await db.execute(select(func.count()).select_from(JiraStaff))).scalar_one()
    with_rate = (
        await db.execute(select(func.count()).select_from(JiraStaff).where(JiraStaff.rate_amount.is_not(None)))
    ).scalar_one()
    last = (await db.execute(select(func.max(JiraStaff.synced_at)))).scalar_one_or_none()
    query = select(JiraStaff).order_by(JiraStaff.full_name, JiraStaff.issue_key)
    if status_group:
        query = query.where(JiraStaff.status_group == status_group)
    rows = (await db.execute(query.limit(2000))).scalars().all()
    if q and q.strip():
        needle = q.strip().casefold()
        rows = [
            r for r in rows
            if needle in " ".join(
                filter(None, [r.full_name, r.email, r.position, r.department, r.issue_key])
            ).casefold()
        ]
    return StaffListOut(
        total=total, with_rate=with_rate, last_synced_at=last,
        items=[
            StaffOut(
                issue_key=r.issue_key, url=_url(r.issue_key), full_name=r.full_name, email=r.email,
                position=r.position, department=r.department, contract_format=r.contract_format,
                rate_raw=r.rate_raw, rate_amount=float(r.rate_amount) if r.rate_amount is not None else None,
                rate_unit=r.rate_unit, payment_date=r.payment_date, manager_name=r.manager_name,
                status=r.status, status_group=r.status_group,
            )
            for r in rows
        ],
    )

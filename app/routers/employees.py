"""CRUD сотрудников."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db.database import get_db
from app.models import Employee, EmploymentPeriod, JiraDeveloper, JiraStaff

router = APIRouter(prefix="/api/employees", tags=["employees"])


def _clean_department(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


class EmployeeCreate(BaseModel):
    full_name: str
    email: EmailStr | None = None
    department: str | None = None


class EmployeeUpdate(BaseModel):
    full_name: str | None = None
    email: EmailStr | None = None
    department: str | None = None  # явный null/"" — снять отдел (см. model_fields_set в update_employee)


class CurrentEmploymentOut(BaseModel):
    employment_type: str
    rate_type: str
    rate_amount: float
    rate_currency: str

    class Config:
        from_attributes = True


class JiraStaffCardOut(BaseModel):
    issue_key: str
    url: str | None = None
    full_name: str
    position: str | None
    department: str | None
    contract_format: str | None
    rate_raw: str | None
    rate_amount: float | None = None
    rate_unit: str | None
    payment_date: str | None = None
    manager_name: str | None = None
    status: str


class JiraDeveloperCardOut(BaseModel):
    issue_key: str
    url: str | None = None
    full_name: str
    role: str | None = None
    project_name: str | None
    cost_by_contract: float | None
    currency: str | None = None
    period_start: date | None = None
    period_end: date | None = None
    status: str


class EmployeeOut(BaseModel):
    id: uuid.UUID
    full_name: str
    email: str | None
    department: str | None = None
    is_active: bool
    created_at: datetime
    current_employment: CurrentEmploymentOut | None = None
    jira_staff_key: str | None = None
    jira_developer_key: str | None = None          # главная карточка Developer (для совместимости)
    jira_developer_keys: list[str] | None = None   # все карточки Developer — по одной на проект
    jira_link_source: str | None = None
    jira_staff: JiraStaffCardOut | None = None
    jira_developer: JiraDeveloperCardOut | None = None
    jira_developers: list[JiraDeveloperCardOut] | None = None

    class Config:
        from_attributes = True


async def _get_employee_or_404(employee_id: uuid.UUID, db: AsyncSession) -> Employee:
    employee = await db.get(Employee, employee_id)
    if not employee:
        raise HTTPException(status_code=404, detail="Сотрудник не найден")
    return employee


async def _current_employment_map(
    db: AsyncSession, employee_ids: set[uuid.UUID]
) -> dict[uuid.UUID, EmploymentPeriod]:
    """Активный на сегодня EmploymentPeriod по каждому сотруднику — чтобы в
    списке было видно, кому уже назначена ставка, а кому ещё нет, не
    открывая карточку каждого по одному."""
    if not employee_ids:
        return {}
    today = date.today()
    result = await db.execute(
        select(EmploymentPeriod).where(
            EmploymentPeriod.employee_id.in_(employee_ids),
            EmploymentPeriod.effective_from <= today,
            (EmploymentPeriod.effective_to.is_(None)) | (EmploymentPeriod.effective_to >= today),
        )
    )
    return {p.employee_id: p for p in result.scalars().all()}


async def _jira_cards(db: AsyncSession, keys: set[str]) -> dict[str, object]:
    """Карточки Jira по ключам (STAFF и Developer лежат в разных таблицах, ключи не пересекаются)."""
    if not keys:
        return {}
    cards: dict[str, object] = {}
    for model in (JiraStaff, JiraDeveloper):
        for row in (await db.execute(select(model).where(model.issue_key.in_(keys)))).scalars().all():
            cards[row.issue_key] = row
    return cards


def _developer_keys(employee: Employee) -> list[str]:
    keys = employee.jira_developer_keys or ([employee.jira_developer_key] if employee.jira_developer_key else [])
    return [k for k in keys if k]


def _jira_url(key: str) -> str:
    from app.config import get_settings

    return f"{get_settings().jira_base_url.rstrip('/')}/browse/{key}"


def _dev_out(d) -> JiraDeveloperCardOut:
    return JiraDeveloperCardOut(
        issue_key=d.issue_key, url=_jira_url(d.issue_key), full_name=d.full_name, role=d.role,
        project_name=d.project_name,
        cost_by_contract=float(d.cost_by_contract) if d.cost_by_contract is not None else None,
        currency=d.currency, period_start=d.period_start, period_end=d.period_end, status=d.status,
    )


def _to_out(
    employee: Employee,
    current_by_employee: dict[uuid.UUID, EmploymentPeriod],
    cards: dict[str, object] | None = None,
) -> EmployeeOut:
    period = current_by_employee.get(employee.id)
    cards = cards or {}
    staff = cards.get(employee.jira_staff_key) if employee.jira_staff_key else None
    dev_keys = _developer_keys(employee)
    developers = [cards[k] for k in dev_keys if k in cards]
    developer = developers[0] if developers else None
    return EmployeeOut(
        jira_staff_key=employee.jira_staff_key,
        jira_developer_key=employee.jira_developer_key,
        jira_developer_keys=dev_keys,
        jira_developers=[_dev_out(d) for d in developers],
        jira_link_source=employee.jira_link_source,
        jira_staff=JiraStaffCardOut(
            issue_key=staff.issue_key, url=_jira_url(staff.issue_key), full_name=staff.full_name,
            position=staff.position, department=staff.department, contract_format=staff.contract_format,
            rate_raw=staff.rate_raw, rate_amount=float(staff.rate_amount) if staff.rate_amount is not None else None,
            rate_unit=staff.rate_unit, payment_date=staff.payment_date, manager_name=staff.manager_name,
            status=staff.status,
        ) if staff is not None else None,
        jira_developer=_dev_out(developer) if developer is not None else None,
        id=employee.id,
        full_name=employee.full_name,
        email=employee.email,
        department=employee.department,
        is_active=employee.is_active,
        created_at=employee.created_at,
        current_employment=CurrentEmploymentOut.model_validate(period) if period else None,
    )


@router.get("/", response_model=list[EmployeeOut])
async def list_employees(
    include_inactive: bool = False,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    query = select(Employee).order_by(Employee.full_name)
    if not include_inactive:
        query = query.where(Employee.is_active.is_(True))
    result = await db.execute(query)
    employees = result.scalars().all()
    current_by_employee = await _current_employment_map(db, {e.id for e in employees})
    cards = await _jira_cards(db, {k for e in employees for k in (e.jira_staff_key, *_developer_keys(e)) if k})
    return [_to_out(e, current_by_employee, cards) for e in employees]


class JiraLinkBody(BaseModel):
    jira_staff_key: str | None = None
    jira_developer_key: str | None = None       # устарело: одна карточка; используйте jira_developer_keys
    jira_developer_keys: list[str] | None = None  # все карточки Developer человека (по проектам)
    auto: bool = False  # true — сбросить ручную привязку и подобрать заново


@router.post("/auto-link-jira")
async def auto_link_jira(db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    """Автопривязка всех сотрудников к карточкам Jira (ручные привязки не трогает)."""
    from app.services.employee_jira_link import auto_link_employees

    return await auto_link_employees(db)


@router.put("/{employee_id}/jira-link", response_model=EmployeeOut)
async def set_jira_link(
    employee_id: uuid.UUID,
    body: JiraLinkBody,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """Ручная привязка к карточкам Jira (null — отвязать; обе пустые + manual — не привязывать вообще);
    `auto: true` возвращает автоподбор."""
    from app.services.employee_jira_link import auto_link_employees

    employee = await _get_employee_or_404(employee_id, db)
    if body.auto:
        employee.jira_link_source = None
        await db.commit()
        await auto_link_employees(db, {employee.id})
        await db.refresh(employee)
    else:
        if body.jira_staff_key and await db.get(JiraStaff, body.jira_staff_key) is None:
            raise HTTPException(status_code=422, detail="Карточка «Сотрудник» не найдена")
        dev_keys = (
            [k for k in body.jira_developer_keys if k]
            if body.jira_developer_keys is not None
            else ([body.jira_developer_key] if body.jira_developer_key else [])
        )
        dev_keys = list(dict.fromkeys(dev_keys))
        for key in dev_keys:
            if await db.get(JiraDeveloper, key) is None:
                raise HTTPException(status_code=422, detail=f"Карточка Developer {key} не найдена")
        employee.jira_staff_key = body.jira_staff_key or None
        employee.jira_developer_key = dev_keys[0] if dev_keys else None
        employee.jira_developer_keys = dev_keys or None
        employee.jira_link_source = "manual"
        await db.commit()
        await db.refresh(employee)
    current_by_employee = await _current_employment_map(db, {employee.id})
    cards = await _jira_cards(db, {k for k in (employee.jira_staff_key, *_developer_keys(employee)) if k})
    return _to_out(employee, current_by_employee, cards)


@router.get("/{employee_id}", response_model=EmployeeOut)
async def get_employee(
    employee_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    employee = await _get_employee_or_404(employee_id, db)
    current_by_employee = await _current_employment_map(db, {employee.id})
    cards = await _jira_cards(db, {k for k in (employee.jira_staff_key, *_developer_keys(employee)) if k})
    return _to_out(employee, current_by_employee, cards)


@router.post("/", response_model=EmployeeOut, status_code=201)
async def create_employee(
    body: EmployeeCreate,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    employee = Employee(full_name=body.full_name, email=body.email, department=_clean_department(body.department))
    db.add(employee)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Сотрудник с таким email уже существует")
    await db.refresh(employee)
    return employee


@router.patch("/{employee_id}", response_model=EmployeeOut)
async def update_employee(
    employee_id: uuid.UUID,
    body: EmployeeUpdate,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    employee = await _get_employee_or_404(employee_id, db)
    if body.full_name is not None:
        employee.full_name = body.full_name
    if body.email is not None:
        employee.email = body.email
    if "department" in body.model_fields_set:
        employee.department = _clean_department(body.department)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Сотрудник с таким email уже существует")
    await db.refresh(employee)
    return employee


@router.delete("/{employee_id}", response_model=EmployeeOut)
async def deactivate_employee(
    employee_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    employee = await _get_employee_or_404(employee_id, db)
    employee.is_active = False
    await db.commit()
    await db.refresh(employee)
    return employee


@router.post("/{employee_id}/activate", response_model=EmployeeOut)
async def activate_employee(
    employee_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    employee = await _get_employee_or_404(employee_id, db)
    employee.is_active = True
    await db.commit()
    await db.refresh(employee)
    return employee

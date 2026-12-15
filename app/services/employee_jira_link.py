"""Автопривязка сотрудников к карточкам Jira (#44).

Сотрудник ↔ карточка «Сотрудник» (STAFF: должность, отдел, договор, ставка) и карточка
Developer (ставка закупки по проектам). Подбор — `same_person` (email, часть email до «@»,
ФИО). Ручная привязка (`jira_link_source = manual`) автоматикой не перезаписывается.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Employee, JiraDeveloper, JiraStaff
from app.services.jira_developers import same_person


def pick_staff_card(name: str | None, email: str | None, cards: list[dict]) -> str | None:
    """Ключ карточки «Сотрудник»: работающий приоритетнее уволенного, затем свежее."""
    found = [c for c in cards if same_person(name, email, c)]
    if not found:
        return None
    best = max(found, key=lambda c: (c.get("status_group") == "working", c.get("updated_jira") or datetime.min))
    return best["issue_key"]


def pick_developer_cards(name: str | None, email: str | None, cards: list[dict]) -> list[str]:
    """Ключи ВСЕХ карточек Developer человека (по одной на проект), лучшие первыми: со ставкой,
    активная, свежее."""
    found = [c for c in cards if same_person(name, email, c)]
    found.sort(
        key=lambda c: (
            c.get("cost_by_contract") is not None,
            c.get("status_group") == "active",
            c.get("updated_jira") or datetime.min,
        ),
        reverse=True,
    )
    return [c["issue_key"] for c in found]


def pick_developer_card(name: str | None, email: str | None, cards: list[dict]) -> str | None:
    """Главная (лучшая) карточка Developer человека."""
    keys = pick_developer_cards(name, email, cards)
    return keys[0] if keys else None


async def load_cards(db: AsyncSession) -> tuple[list[dict], list[dict]]:
    staff = [
        {"issue_key": r.issue_key, "full_name": r.full_name, "email": r.email,
         "status_group": r.status_group, "updated_jira": r.updated_jira}
        for r in (await db.execute(select(JiraStaff))).scalars().all()
    ]
    developers = [
        {"issue_key": r.issue_key, "full_name": r.full_name, "email": r.email,
         "cost_by_contract": float(r.cost_by_contract) if r.cost_by_contract is not None else None,
         "status_group": r.status_group, "updated_jira": r.updated_jira}
        for r in (await db.execute(select(JiraDeveloper))).scalars().all()
    ]
    return staff, developers


async def auto_link_employees(db: AsyncSession, employee_ids: set | None = None) -> dict:
    """Привязывает сотрудников без ручной привязки; возвращает счётчики. Пересчитывает и уже
    автопривязанных (карточки могли появиться/смениться), ручные не трогает."""
    staff, developers = await load_cards(db)
    query = select(Employee).where(Employee.jira_link_source.is_distinct_from("manual"))
    if employee_ids is not None:
        query = query.where(Employee.id.in_(employee_ids))
    stats = {"checked": 0, "linked": 0, "changed": 0, "unlinked": 0}
    for emp in (await db.execute(query)).scalars().all():
        stats["checked"] += 1
        staff_key = pick_staff_card(emp.full_name, emp.email, staff)
        dev_keys = pick_developer_cards(emp.full_name, emp.email, developers)
        dev_key = dev_keys[0] if dev_keys else None
        source = "auto" if (staff_key or dev_key) else None
        current = (emp.jira_staff_key, emp.jira_developer_key, list(emp.jira_developer_keys or []), emp.jira_link_source)
        if current != (staff_key, dev_key, dev_keys, source):
            stats["changed"] += 1
            emp.jira_staff_key, emp.jira_developer_key = staff_key, dev_key
            emp.jira_developer_keys, emp.jira_link_source = (dev_keys or None), source
        if source:
            stats["linked"] += 1
        else:
            stats["unlinked"] += 1
    await db.commit()
    return stats

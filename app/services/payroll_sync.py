"""Свод часов из jira_worklog_sync в payroll_entries (для почасовых).

Помимо часов сразу считаем и деньги: база = часы × ставка на этот период
(SCD-2), gross/net — той же формулой, что при ручном вводе
(`app/services/payroll_calc.py`). Иначе Jira-начисление висело бы с 0 ₽
до ручной правки.
"""

from __future__ import annotations

import uuid
from datetime import date

from loguru import logger
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import EmploymentPeriod, JiraWorklogSync, PayrollEntry
from app.services.payroll_calc import calculate_gross_net, resolve_base_amount


async def _employment_at(db: AsyncSession, employee_id: uuid.UUID, period: date) -> EmploymentPeriod | None:
    """Период занятости/ставки, действовавший у сотрудника на дату period (SCD-2)."""
    result = await db.execute(
        select(EmploymentPeriod).where(
            EmploymentPeriod.employee_id == employee_id,
            EmploymentPeriod.effective_from <= period,
            (EmploymentPeriod.effective_to.is_(None)) | (EmploymentPeriod.effective_to >= period),
        )
    )
    return result.scalar_one_or_none()


async def sync_hours_to_payroll(db: AsyncSession, employee_ids: set[uuid.UUID], periods: set[date]) -> dict:
    """Суммирует jira_worklog_sync по (сотрудник, период) и пишет в
    payroll_entries — только для сотрудников с почасовой ставкой на этот
    период, и только пока начисление в статусе draft (confirmed начисления
    Jira-синк не трогает молча). Для затронутых начислений пересчитывает
    base_amount = часы × ставка и gross/net."""
    created = updated = skipped = 0

    for employee_id in employee_ids:
        for period in periods:
            result = await db.execute(
                select(func.sum(JiraWorklogSync.hours)).where(
                    JiraWorklogSync.employee_id == employee_id,
                    JiraWorklogSync.period == period,
                )
            )
            total_hours = result.scalar_one_or_none()
            if total_hours is None:
                continue

            employment = await _employment_at(db, employee_id, period)
            if not employment or employment.rate_type != "hourly":
                skipped += 1
                continue

            entry_result = await db.execute(
                select(PayrollEntry).where(
                    PayrollEntry.employee_id == employee_id,
                    PayrollEntry.period == period,
                )
            )
            entry = entry_result.scalar_one_or_none()

            if entry is not None and entry.status != "draft":
                logger.warning(
                    "payroll_sync: начисление {} (employee={}, period={}) уже confirmed — "
                    "часы из Jira не применены, требуется ручная сверка",
                    entry.id, employee_id, period,
                )
                skipped += 1
                continue

            total_hours = float(total_hours)
            base = resolve_base_amount(employment, total_hours, explicit_base=None)

            if entry is None:
                gross, net = await calculate_gross_net(db, employment.employment_type, base, 0.0, 0.0)
                db.add(
                    PayrollEntry(
                        employee_id=employee_id,
                        period=period,
                        hours_worked=total_hours,
                        base_amount=base,
                        gross_amount=gross,
                        net_amount=net,
                        source="jira",
                    )
                )
                created += 1
            else:
                entry.hours_worked = total_hours
                entry.base_amount = base
                entry.source = "jira"
                entry.gross_amount, entry.net_amount = await calculate_gross_net(
                    db,
                    employment.employment_type,
                    base,
                    float(entry.bonus_amount),
                    float(entry.penalty_amount),
                )
                updated += 1

    return {"created": created, "updated": updated, "skipped": skipped}

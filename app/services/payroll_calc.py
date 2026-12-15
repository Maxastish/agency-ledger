"""
Единая формула расчёта начисления — используется и роутером
(`app/routers/payroll_entries.py`), и ночным сводом часов из Jira
(`app/services/payroll_sync.py`). Держим в одном месте, чтобы ставка/
округление не разъезжались между ручным вводом и авто-сводом.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import EmploymentPeriod, TaxRule


def resolve_base_amount(
    employment: EmploymentPeriod | None,
    hours_worked: float | None,
    explicit_base: float | None,
) -> float:
    """База начисления: явно заданная > (для почасовых) часы×ставка > оклад > 0."""
    if explicit_base is not None:
        return float(explicit_base)
    if employment and employment.rate_type == "hourly":
        return round(float(hours_worked or 0) * float(employment.rate_amount), 2)
    if employment:
        return float(employment.rate_amount)
    return 0.0


async def calculate_gross_net(
    db: AsyncSession,
    employment_type: str | None,
    base_amount: float,
    bonus_amount: float,
    penalty_amount: float,
) -> tuple[float, float | None]:
    """gross = база + премия − депремирование; net — по tax_rules формы занятости
    (None, если ставка для этой формы ещё не задана бухгалтером)."""
    gross = round(base_amount + bonus_amount - penalty_amount, 2)
    net: float | None = None
    if employment_type:
        result = await db.execute(select(TaxRule).where(TaxRule.employment_type == employment_type))
        rule = result.scalar_one_or_none()
        if rule:
            net = round(gross * (1 - float(rule.tax_rate_pct) / 100), 2)
    return gross, net

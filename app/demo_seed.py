"""Демо-данные на сайте: показать, как работают пустые разделы, пока настоящих данных нет.
Включает и выключает админ переключателем в левой панели (`/api/demo`).

    python -m app.demo_seed            # завести демо
    python -m app.demo_seed --remove   # убрать всё демо

Что создаётся (всё помечено «(демо)» / @demo.invalid, легко убирается):
- 6 сотрудников «… (демо)» (неактивные — в обычных списках не видны), почта `*@demo.invalid`, отдел «Демо»;
- по ставке на каждого (ИП, самозанятый, трудовой, ГПХ);
- подтверждённые начисления за три месяца (текущий и два предыдущих) с авансом, премией и депремированием;
- отсутствия (отпуск, больничный, отгул) у части демо-сотрудников по месяцам;
- налоговые ставки (`tax_rules`) с пометкой «ДЕМО» — только для форм, у которых настоящей ставки ещё нет
  (настоящие не трогаем); «на руки» считается обычной формулой по ставкам таблицы;
- ведомости по всем видам и формам в разных состояниях: старший месяц — оплачены, средний — утверждены,
  текущий — черновики (виден весь путь). Месяц, где уже есть настоящие начисления, пропускается.
Идемпотентно: повторный запуск пересоздаёт демо.
"""

from __future__ import annotations

import asyncio
import sys
from datetime import date, timedelta

from sqlalchemy import delete, func, select

from app.db.database import AsyncSessionLocal
from app.services import statements as svc
from app.models import (
    Employee, EmployeeAbsence, EmploymentPeriod, PayrollEntry, PayrollStatement, PayrollStatementLine, TaxRule,
)
from app.services.payroll_calc import calculate_gross_net

ДЕМО_МЕСЯЦЕВ = 3  # текущий месяц и два предыдущих — чтобы страницы открывались сразу с данными
ДЕМО_ПОЧТА = "@demo.invalid"
ДЕМО_ОТДЕЛ = "Демо"
ДЕМО_ПОМЕТКА = "ДЕМО: условная ставка, не настоящая"
# условные ставки налога — не настоящие; заводятся только там, где настоящей ставки нет
ДЕМО_НАЛОГ = {"ip": 6, "self_employed": 4, "labor_contract": 13, "gph": 13}

# (имя, форма, тип ставки, ставка, часы, аванс, премия, депремирование, комментарий к КПИ)
ДЕМО_ЛЮДИ = [
    ("Иванов Иван (демо)", "ip", "hourly", 2500, 160, 100000, 20000, 0, "План спринта выполнен"),
    ("Петрова Мария (демо)", "ip", "hourly", 3000, 152, 120000, 0, 0, None),
    ("Сидоров Пётр (демо)", "self_employed", "hourly", 2000, 168, 80000, 10000, 5000, "Просрочена одна задача"),
    ("Кузнецова Анна (демо)", "self_employed", "monthly", 120000, None, 60000, 0, 0, None),
    ("Смирнов Олег (демо)", "labor_contract", "monthly", 150000, None, 75000, 30000, 0, "Закрыт релиз"),
    ("Орлова Елена (демо)", "gph", "hourly", 1800, 100, 50000, 0, 0, None),
]

# по месяцам от старшего к текущему: (индекс человека в ДЕМО_ЛЮДИ, вид, день с, день по, комментарий)
ДЕМО_ОТСУТСТВИЯ = [
    [(4, "day_off", 20, 20, "Отгул за переработку")],
    [(0, "vacation", 12, 23, "Ежегодный отпуск")],
    [(2, "sick", 2, 4, "Больничный лист")],
]
# множитель часов по месяцам (от старшего к текущему), чтобы суммы в месяцах отличались
ДЕМО_МНОЖИТЕЛЬ = [0.94, 1.0, 1.05]
# юр. лицо и источник строк реестра (по кругу)
ДЕМО_РЕЕСТР = [("ООО", "СС"), ("ООО", "ВКЛ"), ("ИП", "СС")]


def demo_periods(today: date | None = None) -> list[date]:
    """Первые числа месяцев демо, от старшего к текущему."""
    today = today or date.today()
    index = today.year * 12 + today.month - 1
    return [date((index - k) // 12, (index - k) % 12 + 1, 1) for k in range(ДЕМО_МЕСЯЦЕВ - 1, -1, -1)]


class DemoConflict(Exception):
    """Во всех месяцах демо уже есть настоящие начисления — демо рядом с ними не создаём."""


async def _demo_ids(db) -> list:
    return (await db.execute(select(Employee.id).where(Employee.email.like(f"%{ДЕМО_ПОЧТА}")))).scalars().all()


async def status(db) -> dict:
    ids = await _demo_ids(db)
    periods = []
    if ids:
        rows = (await db.execute(select(PayrollEntry.period).where(PayrollEntry.employee_id.in_(ids)).distinct().order_by(PayrollEntry.period))).scalars().all()
        periods = [p.isoformat() for p in rows]
    # period — самый свежий месяц с демо (на нём открываются страницы)
    return {"exists": bool(ids), "employees": len(ids), "periods": periods, "period": periods[-1] if periods else None}


async def remove(db) -> int:
    await db.execute(delete(TaxRule).where(TaxRule.description == ДЕМО_ПОМЕТКА))
    ids = await _demo_ids(db)
    if not ids:
        await db.commit()
        return 0
    # строки ведомостей — только демо-людей; ведомость убираем, если после этого в ней ничего не осталось
    # (настоящая ведомость за тот же месяц, если вдруг есть, не пострадает)
    touched = (
        await db.execute(select(PayrollStatementLine.statement_id).where(PayrollStatementLine.employee_id.in_(ids)).distinct())
    ).scalars().all()
    await db.execute(delete(PayrollStatementLine).where(PayrollStatementLine.employee_id.in_(ids)))
    for statement_id in touched:
        left = await db.scalar(select(func.count()).select_from(PayrollStatementLine).where(PayrollStatementLine.statement_id == statement_id))
        if not left:
            await db.execute(delete(PayrollStatement).where(PayrollStatement.id == statement_id))
    await db.execute(delete(EmployeeAbsence).where(EmployeeAbsence.employee_id.in_(ids)))
    await db.execute(delete(PayrollEntry).where(PayrollEntry.employee_id.in_(ids)))
    await db.execute(delete(EmploymentPeriod).where(EmploymentPeriod.employee_id.in_(ids)))
    await db.execute(delete(Employee).where(Employee.id.in_(ids)))
    await db.commit()
    return len(ids)


async def seed(db) -> int:
    await remove(db)
    free = []  # месяцы без настоящих начислений
    for period in demo_periods():
        real = await db.scalar(select(func.count()).select_from(PayrollEntry).where(PayrollEntry.period == period))
        if not real:
            free.append(period)
    if not free:
        raise DemoConflict("Во всех месяцах демо уже есть настоящие начисления — демо не создаю")
    all_periods = demo_periods()
    for form, pct in ДЕМО_НАЛОГ.items():
        if await db.scalar(select(func.count()).select_from(TaxRule).where(TaxRule.employment_type == form)) == 0:
            db.add(TaxRule(employment_type=form, tax_rate_pct=pct, description=ДЕМО_ПОМЕТКА))
    await db.flush()
    employees = []
    for i, (name, form, rate_type, rate, hours, advance, bonus, penalty, kpi) in enumerate(ДЕМО_ЛЮДИ, 1):
        employee = Employee(full_name=name, email=f"demo{i}{ДЕМО_ПОЧТА}", department=ДЕМО_ОТДЕЛ, is_active=False)
        db.add(employee)
        await db.flush()
        employees.append(employee)
        db.add(
            EmploymentPeriod(
                employee_id=employee.id, effective_from=date(2025, 1, 1), employment_type=form,
                rate_type=rate_type, rate_amount=rate,
            )
        )
        for period in free:
            k = all_periods.index(period)
            month_hours = round(hours * ДЕМО_МНОЖИТЕЛЬ[k], 2) if hours is not None else None
            base = round(month_hours * rate, 2) if rate_type == "hourly" else float(rate)
            gross, net = await calculate_gross_net(db, form, base, bonus, penalty)
            db.add(
                PayrollEntry(
                    employee_id=employee.id, period=period, base_amount=base, advance_amount=advance,
                    bonus_amount=bonus, penalty_amount=penalty, hours_worked=month_hours, gross_amount=gross,
                    net_amount=net, status="confirmed", source="manual", kpi_text=kpi,
                    kpi_status="done" if kpi and "Просрочена" not in kpi else ("not_done" if kpi else None),
                    bonus_reason="Демо-премия" if bonus else None,
                    penalty_reason="Демо-депремирование" if penalty else None,
                )
            )
    for period in free:
        for index, kind, day_from, day_to, comment in ДЕМО_ОТСУТСТВИЯ[all_periods.index(period)]:
            db.add(
                EmployeeAbsence(
                    employee_id=employees[index].id, kind=kind, comment=comment,
                    date_from=period.replace(day=day_from), date_to=period.replace(day=day_to),
                )
            )
    await db.commit()
    # ведомости по всем видам и формам; старший месяц оплачен, средний утверждён, текущий — черновики
    for period in free:
        await svc.create_all(db, period, "demo")
        k = all_periods.index(period)
        statements = (await db.execute(select(PayrollStatement).where(PayrollStatement.period == period))).scalars().all()
        for statement in statements:
            demo_lines = await svc.lines_of(db, statement.id)
            # поля реестра: юр. лицо и источник — для наглядности чередуем
            for i, line in enumerate(demo_lines):
                line.legal_entity, line.source = ДЕМО_РЕЕСТР[i % len(ДЕМО_РЕЕСТР)]
            await db.commit()
            if k == len(all_periods) - 1 or not demo_lines:
                continue
            await svc.approve(db, statement, "demo")
            if k == 0:
                next_month = (period.replace(day=28) + timedelta(days=4)).replace(day=10)
                await svc.mark_paid(db, statement, "demo", next_month)
    return len(ДЕМО_ЛЮДИ)


async def main() -> None:
    async with AsyncSessionLocal() as db:
        if "--remove" in sys.argv:
            print(f"Убрано демо-сотрудников: {await remove(db)}")
        else:
            print(f"Создано демо-сотрудников: {await seed(db)}; месяцы: {', '.join(f'{p:%Y-%m}' for p in demo_periods())}")


if __name__ == "__main__":
    asyncio.run(main())

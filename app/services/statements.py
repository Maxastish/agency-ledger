"""Ведомости на выплату (#65): формирование из подтверждённых начислений, суммы, жизненный цикл.

Вид ведомости определяет, что выплачивается:
- `month`   — весь месяц: к выплате = net начисления;
- `advance` — аванс: к выплате = аванс начисления;
- `salary`  — зарплата (остаток после аванса): net − аванс.
Форма занятости (ИП / самозанятый / ТК / ГПХ) — по ставке сотрудника на период; None — все формы вместе.
В ведомость попадают только **подтверждённые** начисления (черновые суммы ещё могут меняться) с положительной
суммой к выплате. Снимок значений копируется в строки ведомости: пока она черновик, его можно обновить из
начислений; после утверждения суммы заморожены.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Employee, PayrollEntry, PayrollStatement, PayrollStatementLine
from app.services import payment_register as register
from app.services.payroll_sync import _employment_at

KINDS = ("month", "advance", "salary")
KIND_LABELS = {"month": "Месяц целиком", "advance": "Аванс", "salary": "Зарплата (остаток)"}
FORMS = ("ip", "self_employed", "labor_contract", "gph")
FORM_LABELS = {"ip": "ИП", "self_employed": "Самозанятые", "labor_contract": "Трудовой договор", "gph": "ГПХ"}
STATUSES = ("draft", "approved", "paid")
STATUS_LABELS = {"draft": "Черновик", "approved": "Утверждена", "paid": "Оплачена"}


# поля реестра платежей, которые вводит бухгалтер (029); при «Обновить из начислений» сохраняются по сотруднику
MANUAL_FIELDS = ("legal_entity", "source", "platform", "payment_type", "cooperation_type", "comment", "docs_url")
_CHOICES = {
    "legal_entity": register.LEGAL_ENTITIES, "source": register.SOURCES, "platform": register.PLATFORMS,
    "payment_type": register.PAYMENT_TYPES, "cooperation_type": register.COOPERATION_TYPES,
}


class StatementError(Exception):
    """Понятная причина отказа (статус, повтор, пустая ведомость)."""

    def __init__(self, message: str, code: int = 409):
        super().__init__(message)
        self.code = code


def to_pay(kind: str, net: float | None, advance: float) -> float:
    net = float(net or 0)
    advance = float(advance or 0)
    if kind == "advance":
        return round(advance, 2)
    if kind == "salary":
        return round(net - advance, 2)
    return round(net, 2)


def statement_title(period: date, kind: str, employment_type: str | None) -> str:
    months = ("январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь")
    form = FORM_LABELS.get(employment_type, "все формы занятости") if employment_type else "все формы занятости"
    return f"{KIND_LABELS[kind]} · {months[period.month - 1]} {period.year} · {form}"


async def collect_lines(db: AsyncSession, period: date, kind: str, employment_type: str | None) -> tuple[list[dict], int]:
    """Строки ведомости из подтверждённых начислений + сколько начислений за месяц ещё не подтверждено."""
    period = period.replace(day=1)
    rows = (
        await db.execute(
            select(PayrollEntry, Employee)
            .join(Employee, Employee.id == PayrollEntry.employee_id)
            .where(PayrollEntry.period == period)
            .order_by(Employee.full_name)
        )
    ).all()
    lines: list[dict] = []
    drafts = 0
    for entry, employee in rows:
        if entry.status != "confirmed":
            drafts += 1
            continue
        employment = await _employment_at(db, employee.id, period)
        form = employment.employment_type if employment else None
        if employment_type is not None and form != employment_type:
            continue
        amount = to_pay(kind, entry.net_amount, entry.advance_amount)
        if amount <= 0:
            continue
        lines.append(
            {
                "employee_id": employee.id, "entry_id": entry.id, "full_name": employee.full_name,
                "email": employee.email, "employment_type": form,
                "hours": float(entry.hours_worked) if entry.hours_worked is not None else None,
                "base_amount": float(entry.base_amount or 0), "bonus_amount": float(entry.bonus_amount or 0),
                "penalty_amount": float(entry.penalty_amount or 0),
                "gross_amount": float(entry.gross_amount) if entry.gross_amount is not None else None,
                "net_amount": float(entry.net_amount) if entry.net_amount is not None else None,
                "advance_amount": float(entry.advance_amount or 0), "to_pay": amount,
            }
        )
    return lines, drafts


def totals(lines) -> dict:
    def total(attr):
        return round(sum(float(getattr(l, attr) or 0) for l in lines), 2)

    return {
        "count": len(lines), "base": total("base_amount"), "bonus": total("bonus_amount"), "penalty": total("penalty_amount"),
        "gross": total("gross_amount"), "net": total("net_amount"), "advance": total("advance_amount"), "to_pay": total("to_pay"),
    }


async def create_statement(
    db: AsyncSession, period: date, kind: str, employment_type: str | None, user_email: str | None
) -> PayrollStatement:
    if kind not in KINDS:
        raise StatementError("Неизвестный вид ведомости", 422)
    if employment_type is not None and employment_type not in FORMS:
        raise StatementError("Неизвестная форма занятости", 422)
    period = period.replace(day=1)
    exists = (
        await db.execute(
            select(PayrollStatement).where(
                PayrollStatement.period == period, PayrollStatement.kind == kind,
                (PayrollStatement.employment_type == employment_type)
                if employment_type is not None
                else PayrollStatement.employment_type.is_(None),
            )
        )
    ).scalar_one_or_none()
    if exists is not None:
        raise StatementError("Такая ведомость за этот период уже есть")
    lines, drafts = await collect_lines(db, period, kind, employment_type)
    if not lines:
        hint = f" (неподтверждённых начислений: {drafts})" if drafts else ""
        raise StatementError("Нет подтверждённых начислений с суммой к выплате для этой ведомости" + hint, 422)
    statement = PayrollStatement(period=period, kind=kind, employment_type=employment_type, created_by=user_email)
    db.add(statement)
    await db.flush()
    for line in lines:
        db.add(PayrollStatementLine(statement_id=statement.id, **line))
    await db.commit()
    await db.refresh(statement)
    return statement


async def create_all(db: AsyncSession, period: date, user_email: str | None) -> dict:
    """Заранее все виды: месяц / аванс / остаток × все формы вместе и по каждой форме — те, где есть строки и
    которых ещё нет. Лишние потом удаляются (пока черновики)."""
    created, skipped = [], 0
    for kind in KINDS:
        for form in (None, *FORMS):
            try:
                created.append(await create_statement(db, period, kind, form, user_email))
            except StatementError:
                await db.rollback()
                skipped += 1
    return {"created": len(created), "skipped": skipped}


async def refresh_statement(db: AsyncSession, statement: PayrollStatement) -> dict:
    if statement.status != "draft":
        raise StatementError("Обновить можно только черновик: после утверждения суммы заморожены")
    lines, drafts = await collect_lines(db, statement.period, statement.kind, statement.employment_type)
    old = (await db.execute(select(PayrollStatementLine).where(PayrollStatementLine.statement_id == statement.id))).scalars().all()
    manual = {l.employee_id: {f: getattr(l, f) for f in MANUAL_FIELDS} for l in old}
    for line in old:
        await db.delete(line)
    await db.flush()
    for line in lines:
        db.add(PayrollStatementLine(statement_id=statement.id, **line, **manual.get(line["employee_id"], {})))
    statement.refreshed_at = datetime.utcnow()
    await db.commit()
    return {"lines": len(lines), "unconfirmed_entries": drafts}


async def lines_of(db: AsyncSession, statement_id) -> list[PayrollStatementLine]:
    return list(
        (
            await db.execute(
                select(PayrollStatementLine)
                .where(PayrollStatementLine.statement_id == statement_id)
                .order_by(PayrollStatementLine.full_name)
            )
        ).scalars().all()
    )


async def approve(db: AsyncSession, statement: PayrollStatement, user_email: str | None) -> None:
    if statement.status != "draft":
        raise StatementError("Утвердить можно только черновик")
    if not await lines_of(db, statement.id):
        raise StatementError("В ведомости нет строк", 422)
    statement.status, statement.approved_by, statement.approved_at = "approved", user_email, datetime.utcnow()
    await db.commit()


async def reopen(db: AsyncSession, statement: PayrollStatement) -> None:
    if statement.status != "approved":
        raise StatementError("В черновик можно вернуть только утверждённую, не оплаченную ведомость")
    statement.status, statement.approved_by, statement.approved_at = "draft", None, None
    await db.commit()


async def mark_paid(db: AsyncSession, statement: PayrollStatement, user_email: str | None, paid_date: date | None) -> None:
    if statement.status != "approved":
        raise StatementError("Отметить оплату можно только у утверждённой ведомости")
    statement.status, statement.paid_by, statement.paid_at = "paid", user_email, datetime.utcnow()
    statement.paid_date = paid_date or date.today()
    await db.commit()


async def unpay(db: AsyncSession, statement: PayrollStatement) -> None:
    if statement.status != "paid":
        raise StatementError("Ведомость не оплачена")
    statement.status, statement.paid_by, statement.paid_at, statement.paid_date = "approved", None, None, None
    await db.commit()


async def project_names(db: AsyncSession) -> dict[str, str | None]:
    """Ключ проекта Jira → название по вкладке клиента (`jira_project_links`); нет связи — None."""
    from app.models import JiraProjectLink, OutsourceProjectRow

    tabs = {
        gid: title
        for gid, title in (await db.execute(select(OutsourceProjectRow.tab_gid, OutsourceProjectRow.tab_title).distinct())).all()
    }
    return {
        key: tabs.get(gid)
        for key, gid in (await db.execute(select(JiraProjectLink.jira_project_key, JiraProjectLink.tab_gid))).all()
    }


async def hours_statement(db: AsyncSession, period: date) -> dict:
    """Ведомость часов за месяц: сотрудники × проекты Jira (часы из `jira_worklog_sync`). Строится на лету, без
    статусов: часы в Jira могут меняться до закрытия месяца. Название проекта — по вкладке клиента, если ключ
    связан с ней (`jira_project_links`)."""
    from sqlalchemy import func

    from app.models import JiraWorklogSync

    period = period.replace(day=1)
    rows = (
        await db.execute(
            select(Employee.id, Employee.full_name, JiraWorklogSync.jira_project_key, func.sum(JiraWorklogSync.hours))
            .join(Employee, Employee.id == JiraWorklogSync.employee_id)
            .where(JiraWorklogSync.period == period)
            .group_by(Employee.id, Employee.full_name, JiraWorklogSync.jira_project_key)
        )
    ).all()
    names = await project_names(db)
    people: dict = {}
    project_totals: dict[str, float] = {}
    for emp_id, name, key, hours in rows:
        hours = round(float(hours or 0), 4)
        person = people.setdefault(emp_id, {"employee_id": emp_id, "full_name": name, "projects": {}, "total_hours": 0.0})
        person["projects"][key] = round(person["projects"].get(key, 0) + hours, 4)
        person["total_hours"] = round(person["total_hours"] + hours, 4)
        project_totals[key] = round(project_totals.get(key, 0) + hours, 4)
    projects = [
        {"key": key, "name": names.get(key), "total_hours": total}
        for key, total in sorted(project_totals.items(), key=lambda kv: (-kv[1], kv[0]))
    ]
    return {
        "period": period,
        "projects": projects,
        "rows": sorted(people.values(), key=lambda p: p["full_name"]),
        "total_hours": round(sum(project_totals.values()), 4),
    }


async def employee_entries(db: AsyncSession, employee_id, period: date) -> list[dict]:
    """Часы сотрудника за месяц списком: дата, задача (с названием), проект, часы — по дневной разбивке
    (`jira_worklog_daily`); название задачи — из `jira_worklog_sync` (хранится по месяцам)."""
    import calendar

    from sqlalchemy import func

    from app.models import JiraWorklogDaily, JiraWorklogSync

    first = period.replace(day=1)
    last = first.replace(day=calendar.monthrange(first.year, first.month)[1])
    rows = (
        await db.execute(
            select(
                JiraWorklogDaily.work_date, JiraWorklogDaily.jira_issue_key,
                JiraWorklogDaily.jira_project_key, func.sum(JiraWorklogDaily.hours),
            )
            .where(JiraWorklogDaily.employee_id == employee_id, JiraWorklogDaily.work_date.between(first, last))
            .group_by(JiraWorklogDaily.work_date, JiraWorklogDaily.jira_issue_key, JiraWorklogDaily.jira_project_key)
            .order_by(JiraWorklogDaily.work_date, JiraWorklogDaily.jira_issue_key)
        )
    ).all()
    summaries = dict(
        (
            await db.execute(
                select(JiraWorklogSync.jira_issue_key, JiraWorklogSync.issue_summary)
                .where(JiraWorklogSync.employee_id == employee_id, JiraWorklogSync.period == first)
            )
        ).all()
    )
    return [
        {
            "work_date": day, "issue_key": issue, "issue_summary": summaries.get(issue),
            "project_key": project, "hours": round(float(hours or 0), 4),
        }
        for day, issue, project, hours in rows
    ]


async def employee_timesheet(db: AsyncSession, employee_id, period: date) -> dict | None:
    """Табель сотрудника за месяц: проекты Jira × дни (часы из `jira_worklog_daily`). None — сотрудника нет."""
    import calendar

    from sqlalchemy import func

    from app.models import JiraWorklogDaily

    employee = await db.get(Employee, employee_id)
    if employee is None:
        return None
    first = period.replace(day=1)
    last = first.replace(day=calendar.monthrange(first.year, first.month)[1])
    rows = (
        await db.execute(
            select(JiraWorklogDaily.jira_project_key, JiraWorklogDaily.work_date, func.sum(JiraWorklogDaily.hours))
            .where(JiraWorklogDaily.employee_id == employee_id, JiraWorklogDaily.work_date.between(first, last))
            .group_by(JiraWorklogDaily.jira_project_key, JiraWorklogDaily.work_date)
        )
    ).all()
    names = await project_names(db)
    by_project: dict[str, dict[int, float]] = {}
    for key, day, hours in rows:
        cell = by_project.setdefault(key, {})
        cell[day.day] = round(cell.get(day.day, 0) + float(hours or 0), 4)
    projects = [
        {"key": key, "name": names.get(key), "days": days, "total_hours": round(sum(days.values()), 4)}
        for key, days in by_project.items()
    ]
    projects.sort(key=lambda p: (-p["total_hours"], p["key"]))
    day_totals = {d: round(sum(p["days"].get(d, 0) for p in projects), 4) for d in range(1, last.day + 1)}
    return {
        "employee_id": employee.id,
        "full_name": employee.full_name,
        "email": employee.email,
        "period": first,
        "days_in_month": last.day,
        "projects": projects,
        "entries": await employee_entries(db, employee_id, first),
        "day_totals": day_totals,
        "total_hours": round(sum(p["total_hours"] for p in projects), 4),
    }


def _clean(values: dict) -> dict:
    """Только поля реестра; значение из списка или пусто (сброс к умолчанию); текст обрезается по краям."""
    cleaned = {}
    for field, value in values.items():
        if field not in MANUAL_FIELDS:
            continue
        value = value.strip() if isinstance(value, str) else value
        value = value or None
        if value is not None and field in _CHOICES and value not in _CHOICES[field]:
            raise StatementError(f"Недопустимое значение «{value}» для поля {field}", 422)
        cleaned[field] = value
    return cleaned


def _editable(statement: PayrollStatement) -> None:
    if statement.status == "paid":
        raise StatementError("Ведомость оплачена — поля реестра закрыты. Отмените оплату, чтобы править")


async def update_line(db: AsyncSession, statement: PayrollStatement, line_id, values: dict) -> PayrollStatementLine:
    _editable(statement)
    line = await db.get(PayrollStatementLine, line_id)
    if line is None or line.statement_id != statement.id:
        raise StatementError("Строка не найдена", 404)
    for field, value in _clean(values).items():
        setattr(line, field, value)
    await db.commit()
    return line


async def update_all_lines(db: AsyncSession, statement: PayrollStatement, values: dict) -> int:
    """Поле реестра сразу во всех строках ведомости («для всех»)."""
    _editable(statement)
    cleaned = _clean(values)
    lines = await lines_of(db, statement.id)
    for line in lines:
        for field, value in cleaned.items():
            setattr(line, field, value)
    await db.commit()
    return len(lines)


async def register_rows(db: AsyncSession, statement: PayrollStatement, lines: list[PayrollStatementLine]) -> list[dict]:
    """Строки реестра (отдел берётся у сотрудника на сегодня)."""
    ids = {l.employee_id for l in lines}
    departments = {}
    if ids:
        rows = (await db.execute(select(Employee.id, Employee.department).where(Employee.id.in_(ids)))).all()
        departments = {r[0]: r[1] for r in rows}
    return [register.register_row(statement, l, departments.get(l.employee_id)) for l in lines]


def register_date(statement: PayrollStatement) -> date:
    """Дата реестра: дата выплаты, если оплачена, иначе сегодня."""
    return statement.paid_date or date.today()

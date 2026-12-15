"""Ведомости на выплату (#65): формирование, просмотр, утверждение, оплата, выгрузка CSV / Excel / PDF.

Создавать, обновлять черновик, отмечать оплату и выгружать могут admin и accountant;
утверждать (и возвращать в черновик, отменять оплату) — только admin (директор)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user, require_admin
from app.db.database import get_db
from app.models import PayrollStatement, PayrollStatementLine
from app.services import payment_register as register
from app.services import statement_export as export
from app.services import statements as svc

router = APIRouter(prefix="/api/statements", tags=["statements"])


class LineOut(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    full_name: str
    email: str | None
    employment_type: str | None
    hours: float | None
    base_amount: float
    bonus_amount: float
    penalty_amount: float
    gross_amount: float | None
    net_amount: float | None
    advance_amount: float
    to_pay: float
    register: dict | None = None   # строка реестра платежей (#75): значения как в шаблоне


class StatementOut(BaseModel):
    id: uuid.UUID
    period: date
    kind: str
    kind_label: str
    employment_type: str | None
    form_label: str
    title: str
    status: str
    status_label: str
    comment: str | None
    created_by: str | None
    created_at: datetime
    refreshed_at: datetime | None
    approved_by: str | None
    approved_at: datetime | None
    paid_by: str | None
    paid_at: datetime | None
    paid_date: date | None
    totals: dict


class StatementDetail(StatementOut):
    lines: list[LineOut]
    unconfirmed_entries: int = 0
    register_title: str | None = None
    register_options: dict | None = None


def _out(statement: PayrollStatement, lines: list[PayrollStatementLine]) -> dict:
    return {
        "id": statement.id, "period": statement.period, "kind": statement.kind,
        "kind_label": svc.KIND_LABELS.get(statement.kind, statement.kind),
        "employment_type": statement.employment_type,
        "form_label": svc.FORM_LABELS.get(statement.employment_type, "Все формы") if statement.employment_type else "Все формы",
        "title": svc.statement_title(statement.period, statement.kind, statement.employment_type),
        "status": statement.status, "status_label": svc.STATUS_LABELS.get(statement.status, statement.status),
        "comment": statement.comment, "created_by": statement.created_by, "created_at": statement.created_at,
        "refreshed_at": statement.refreshed_at, "approved_by": statement.approved_by, "approved_at": statement.approved_at,
        "paid_by": statement.paid_by, "paid_at": statement.paid_at, "paid_date": statement.paid_date,
        "totals": svc.totals(lines),
    }


def _line_out(line: PayrollStatementLine, register: dict | None = None) -> LineOut:
    def num(v):
        return float(v) if v is not None else None

    return LineOut(
        id=line.id, employee_id=line.employee_id, full_name=line.full_name, email=line.email,
        employment_type=line.employment_type, hours=num(line.hours), base_amount=num(line.base_amount) or 0,
        bonus_amount=num(line.bonus_amount) or 0, penalty_amount=num(line.penalty_amount) or 0,
        gross_amount=num(line.gross_amount), net_amount=num(line.net_amount), advance_amount=num(line.advance_amount) or 0,
        to_pay=num(line.to_pay) or 0, register=register,
    )


async def _get(db: AsyncSession, statement_id: uuid.UUID) -> PayrollStatement:
    statement = await db.get(PayrollStatement, statement_id)
    if statement is None:
        raise HTTPException(status_code=404, detail="Ведомость не найдена")
    return statement


def _fail(exc: svc.StatementError) -> HTTPException:
    return HTTPException(status_code=exc.code, detail=str(exc))


class StatementCreate(BaseModel):
    period: date
    kind: Literal["month", "advance", "salary"]
    employment_type: Literal["ip", "self_employed", "labor_contract", "gph"] | None = None


class GenerateAll(BaseModel):
    period: date


class PayBody(BaseModel):
    paid_date: date | None = None


class CommentBody(BaseModel):
    comment: str | None = None


class RegisterFields(BaseModel):
    """Поля реестра платежей (#75). Пустая строка / null — вернуть значение по умолчанию. Применяются только переданные."""

    legal_entity: str | None = None
    source: str | None = None
    platform: str | None = None
    payment_type: str | None = None
    cooperation_type: str | None = None
    comment: str | None = None
    docs_url: str | None = None


@router.get("/", response_model=list[StatementOut])
async def list_statements(
    period: date | None = None, status: str | None = None,
    db: AsyncSession = Depends(get_db), _=Depends(get_current_user),
):
    query = select(PayrollStatement).order_by(PayrollStatement.period.desc(), PayrollStatement.kind, PayrollStatement.employment_type)
    if period:
        query = query.where(PayrollStatement.period == period.replace(day=1))
    if status:
        query = query.where(PayrollStatement.status == status)
    statements = (await db.execute(query)).scalars().all()
    result = []
    for st in statements:
        result.append(_out(st, await svc.lines_of(db, st.id)))
    return result


@router.post("/", response_model=StatementOut, status_code=201)
async def create_statement(body: StatementCreate, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    try:
        st = await svc.create_statement(db, body.period, body.kind, body.employment_type, getattr(user, "email", None))
    except svc.StatementError as exc:
        raise _fail(exc)
    return _out(st, await svc.lines_of(db, st.id))


@router.post("/generate-all")
async def generate_all(body: GenerateAll, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Сформировать заранее все виды за месяц (месяц / аванс / остаток × формы занятости) — те, где есть что платить."""
    return await svc.create_all(db, body.period, getattr(user, "email", None))


@router.get("/hours")
async def hours_report(period: date, db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    """Ведомость часов за месяц: сотрудники × проекты Jira (на лету, без статусов)."""
    return await svc.hours_statement(db, period)


@router.get("/hours/export")
async def hours_export(
    period: date, format: Literal["csv", "xlsx", "pdf"] = "xlsx",
    db: AsyncSession = Depends(get_db), _=Depends(get_current_user),
):
    data = await svc.hours_statement(db, period)
    stem = export.hours_file_stem(data)
    if format == "csv":
        content, media = export.hours_csv(data), "text/csv; charset=utf-8"
    elif format == "pdf":
        content, media = export.hours_pdf(data), "application/pdf"
    else:
        content, media = export.hours_xlsx(data), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(content=content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{stem}.{format}"'})


@router.get("/hours/employee/export")
async def employee_hours_export(
    employee_id: uuid.UUID, period: date,
    db: AsyncSession = Depends(get_db), _=Depends(get_current_user),
):
    """Табель сотрудника за месяц в Excel: проекты Jira × дни, часы на пересечении (#67)."""
    data = await svc.employee_timesheet(db, employee_id, period)
    if data is None:
        raise HTTPException(404, "Сотрудник не найден")
    if not data["projects"]:
        raise HTTPException(404, "За этот месяц у сотрудника нет дневных часов из Jira")
    stem = export.timesheet_file_stem(data)
    media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(content=export.timesheet_xlsx(data), media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="{stem}.xlsx"'})


@router.get("/{statement_id}", response_model=StatementDetail)
async def get_statement(statement_id: uuid.UUID, db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    st = await _get(db, statement_id)
    lines = await svc.lines_of(db, st.id)
    unconfirmed = 0
    if st.status == "draft":
        _, unconfirmed = await svc.collect_lines(db, st.period, st.kind, st.employment_type)
    rows = await svc.register_rows(db, st, lines)
    return {
        **_out(st, lines), "lines": [_line_out(l, r) for l, r in zip(lines, rows)], "unconfirmed_entries": unconfirmed,
        "register_title": register.register_title(svc.register_date(st)),
        "register_options": {
            "legal_entity": list(register.LEGAL_ENTITIES), "source": list(register.SOURCES),
            "platform": list(register.PLATFORMS), "payment_type": list(register.PAYMENT_TYPES),
            "cooperation_type": list(register.COOPERATION_TYPES),
        },
    }


@router.post("/{statement_id}/refresh")
async def refresh(statement_id: uuid.UUID, db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    st = await _get(db, statement_id)
    try:
        return await svc.refresh_statement(db, st)
    except svc.StatementError as exc:
        raise _fail(exc)


@router.post("/{statement_id}/approve", response_model=StatementOut)
async def approve(statement_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(require_admin)):
    st = await _get(db, statement_id)
    try:
        await svc.approve(db, st, getattr(user, "email", None))
    except svc.StatementError as exc:
        raise _fail(exc)
    return _out(st, await svc.lines_of(db, st.id))


@router.post("/{statement_id}/reopen", response_model=StatementOut)
async def reopen(statement_id: uuid.UUID, db: AsyncSession = Depends(get_db), _=Depends(require_admin)):
    st = await _get(db, statement_id)
    try:
        await svc.reopen(db, st)
    except svc.StatementError as exc:
        raise _fail(exc)
    return _out(st, await svc.lines_of(db, st.id))


@router.post("/{statement_id}/pay", response_model=StatementOut)
async def pay(statement_id: uuid.UUID, body: PayBody | None = None, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    st = await _get(db, statement_id)
    try:
        await svc.mark_paid(db, st, getattr(user, "email", None), body.paid_date if body else None)
    except svc.StatementError as exc:
        raise _fail(exc)
    return _out(st, await svc.lines_of(db, st.id))


@router.post("/{statement_id}/unpay", response_model=StatementOut)
async def unpay(statement_id: uuid.UUID, db: AsyncSession = Depends(get_db), _=Depends(require_admin)):
    st = await _get(db, statement_id)
    try:
        await svc.unpay(db, st)
    except svc.StatementError as exc:
        raise _fail(exc)
    return _out(st, await svc.lines_of(db, st.id))


@router.patch("/{statement_id}", response_model=StatementOut)
async def set_comment(statement_id: uuid.UUID, body: CommentBody, db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    st = await _get(db, statement_id)
    st.comment = (body.comment or "").strip() or None
    await db.commit()
    return _out(st, await svc.lines_of(db, st.id))


@router.patch("/{statement_id}/lines/{line_id}")
async def update_line(
    statement_id: uuid.UUID, line_id: uuid.UUID, body: RegisterFields,
    db: AsyncSession = Depends(get_db), _=Depends(get_current_user),
):
    """Поля реестра одной строки: юр. лицо, источник, платформа, вид оплаты, вид сотрудничества, комментарий, ссылка."""
    st = await _get(db, statement_id)
    try:
        line = await svc.update_line(db, st, line_id, body.model_dump(exclude_unset=True))
    except svc.StatementError as exc:
        raise _fail(exc)
    return (await svc.register_rows(db, st, [line]))[0]


@router.patch("/{statement_id}/lines")
async def update_all_lines(
    statement_id: uuid.UUID, body: RegisterFields, db: AsyncSession = Depends(get_db), _=Depends(get_current_user),
):
    """То же значение сразу во всех строках ведомости («для всех»)."""
    st = await _get(db, statement_id)
    try:
        count = await svc.update_all_lines(db, st, body.model_dump(exclude_unset=True))
    except svc.StatementError as exc:
        raise _fail(exc)
    return {"updated": count}


@router.delete("/{statement_id}", status_code=204)
async def delete_statement(statement_id: uuid.UUID, db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    st = await _get(db, statement_id)
    if st.status != "draft":
        raise HTTPException(status_code=409, detail="Удалить можно только черновик")
    await db.delete(st)
    await db.commit()


@router.get("/{statement_id}/export")
async def export_statement(
    statement_id: uuid.UUID, format: Literal["csv", "xlsx", "pdf"] = "xlsx",
    db: AsyncSession = Depends(get_db), _=Depends(get_current_user),
):
    st = await _get(db, statement_id)
    lines = await svc.lines_of(db, st.id)
    stem = export.file_stem(st)
    rows, day = await svc.register_rows(db, st, lines), svc.register_date(st)
    if format == "csv":
        content, media = export.to_csv(st, lines, rows, day), "text/csv; charset=utf-8"
    elif format == "pdf":
        content, media = export.to_pdf(st, lines, rows, day), "application/pdf"
    else:
        content, media = export.to_xlsx(st, lines, rows, day), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(content=content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{stem}.{format}"'})

"""Статус/ручной триггер синхронизации двух бухгалтерских Google-таблиц
("Аутстафф-выручка", V2) + чтение снэпшотов и их истории."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Body, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user, require_admin
from app.db.database import get_db
from app.models import CompanyPnlSnapshot, OutsourceBudgetSnapshot, OutstaffPnlSnapshot, ServiceBudgetSnapshot

router = APIRouter(prefix="/api/sheets-sync", tags=["sheets-sync"])


class TableStatus(BaseModel):
    last_synced_at: datetime | None
    current_rows: int
    available_periods: list[date]
    last_error: str | None = None


class SheetsSyncStatus(BaseModel):
    configured: bool
    outstaff_pnl: TableStatus
    outsource_budget: TableStatus
    company_pnl: TableStatus
    services_budget: TableStatus


class SyncRunRequest(BaseModel):
    source: Literal["outstaff_pnl", "outsource_budget", "outsource_projects", "company_pnl", "services_budget"] | None = None
    tab: str | None = None  # для разового бэкфилла, напр. "PnL_2025" / "Июль_26" / "Август 2026"
    year: int | None = None  # год, за который обновить всё: вкладки вычисляются/находятся сами


class OutstaffPnlOut(BaseModel):
    id: uuid.UUID
    period: date
    specialist_name: str
    manager_name: str | None
    project: str
    client_name: str | None
    stack: str
    purchase_rate: float | None
    sale_rate: float | None
    bmp_hours: float | None
    bmp_revenue: float | None
    bmp_extra_costs: float | None
    bmp_expense: float | None
    op_hours: float | None
    op_revenue: float | None
    op_extra_costs: float | None
    op_expense: float | None
    fact_hours: float | None
    fact_revenue: float | None
    fact_extra_costs: float | None
    fact_expense: float | None
    bmp_margin: float | None
    bmp_margin_pct: float | None
    op_margin: float | None
    op_margin_pct: float | None
    fact_margin: float | None
    fact_margin_pct: float | None
    source_tab: str
    parse_warnings: list | None
    valid_from: datetime
    valid_to: datetime | None
    last_seen_at: datetime

    class Config:
        from_attributes = True


class OutsourceBudgetOut(BaseModel):
    id: uuid.UUID
    period: date
    client_name: str
    work_name: str
    date_start: date | None
    date_end: date | None
    bmp_income: float | None
    bmp_expense: float | None
    op_income: float | None
    op_expense: float | None
    fact_income: float | None
    fact_expense: float | None
    fact_income_agreed: float | None
    bmp_margin: float | None
    bmp_margin_pct: float | None
    op_margin: float | None
    op_margin_pct: float | None
    fact_margin: float | None
    fact_margin_pct: float | None
    parse_warnings: list | None
    valid_from: datetime
    valid_to: datetime | None
    last_seen_at: datetime

    class Config:
        from_attributes = True


class ServiceBudgetOut(BaseModel):
    id: uuid.UUID
    period: date
    service_name: str
    description: str | None
    due_date: date | None
    currency: str | None
    unit_price: float | None
    quantity: float | None
    amount_rub: float | None
    fx_rate: float | None
    amount_to_pay: float | None
    payment_source: str | None
    payment_status: str | None
    parse_warnings: list | None
    valid_from: datetime
    valid_to: datetime | None
    last_seen_at: datetime

    class Config:
        from_attributes = True


class CompanyPnlOut(BaseModel):
    id: uuid.UUID
    period: date
    section: str
    metric_label: str
    bmp: float | None
    opp: float | None
    fact: float | None
    source_tab: str
    source_row_number: int | None
    parse_warnings: list | None
    valid_from: datetime
    valid_to: datetime | None
    last_seen_at: datetime

    class Config:
        from_attributes = True


@router.get("/status", response_model=SheetsSyncStatus)
async def sync_status(
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    from app.services.sheets_client import get_sync_status

    return await get_sync_status(db)


@router.post("/run")
async def trigger_sync(body: SyncRunRequest | None = Body(default=None), _=Depends(require_admin)):
    """Синхронный запуск — пользователь ждёт несколько секунд и сразу видит,
    что получилось, а не «запущено в фоне, смотри логи»."""
    from app.services.sheets_client import run_sheets_sync

    body = body or SyncRunRequest()
    return await run_sheets_sync(year=body.year, source=body.source, tab=body.tab)


@router.get("/outstaff-pnl", response_model=list[OutstaffPnlOut])
async def list_outstaff_pnl(
    period: date | None = None,
    client: str | None = None,
    specialist: str | None = None,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    query = select(OutstaffPnlSnapshot).where(OutstaffPnlSnapshot.valid_to.is_(None))
    if period:
        query = query.where(OutstaffPnlSnapshot.period == period)
    if client:
        query = query.where(OutstaffPnlSnapshot.client_name == client)
    if specialist:
        query = query.where(OutstaffPnlSnapshot.specialist_name == specialist)
    query = query.order_by(OutstaffPnlSnapshot.period.desc(), OutstaffPnlSnapshot.specialist_name)
    result = await db.execute(query)
    return result.scalars().all()


@router.get("/outstaff-pnl/history", response_model=list[OutstaffPnlOut])
async def outstaff_pnl_history(
    specialist_name: str,
    project: str,
    stack: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    query = (
        select(OutstaffPnlSnapshot)
        .where(
            OutstaffPnlSnapshot.specialist_name == specialist_name,
            OutstaffPnlSnapshot.project == project,
            OutstaffPnlSnapshot.stack == stack,
        )
        .order_by(OutstaffPnlSnapshot.valid_from)
    )
    result = await db.execute(query)
    return result.scalars().all()


@router.get("/outsource-budget", response_model=list[OutsourceBudgetOut])
async def list_outsource_budget(
    period: date | None = None,
    client: str | None = None,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    query = select(OutsourceBudgetSnapshot).where(OutsourceBudgetSnapshot.valid_to.is_(None))
    if period:
        query = query.where(OutsourceBudgetSnapshot.period == period)
    if client:
        query = query.where(OutsourceBudgetSnapshot.client_name == client)
    query = query.order_by(OutsourceBudgetSnapshot.period.desc(), OutsourceBudgetSnapshot.client_name)
    result = await db.execute(query)
    return result.scalars().all()


class SheetTabOut(BaseModel):
    title: str
    gid: int


class OutsourceBudgetTabsOut(BaseModel):
    configured: bool
    tabs: list[SheetTabOut]


@router.get("/outsource-budget/tabs", response_model=OutsourceBudgetTabsOut)
async def outsource_budget_tabs(_=Depends(get_current_user)):
    """Вкладки таблицы «Бюджет Аутсорса» с gid — фронт по имени клиента находит
    его вкладку и делает прямую ссылку. Если Google недоступен — просто пустой
    список, страница продолжает работать без ссылок."""
    from loguru import logger

    from app.services.sheets_client import get_outsource_budget_tabs

    try:
        tabs = await get_outsource_budget_tabs()
    except Exception as exc:
        logger.warning("sheets_sync: не удалось получить вкладки Бюджета Аутсорса — {}", exc)
        return OutsourceBudgetTabsOut(configured=True, tabs=[])
    return OutsourceBudgetTabsOut(configured=tabs is not None, tabs=tabs or [])


class SheetTabContentOut(BaseModel):
    title: str
    gid: int
    rows: list[list[str]]
    total_rows: int
    total_cols: int
    truncated: bool
    fetched_at: datetime


@router.get("/outsource-budget/tab", response_model=SheetTabContentOut)
async def outsource_budget_tab(gid: int, _=Depends(get_current_user)):
    """Содержимое вкладки клиента из «Бюджета Аутсорса» — чтобы открыть её на сайте,
    а не только ссылкой на Google Таблицу. Читается вживую, кэш 3 минуты."""
    from fastapi import HTTPException
    from loguru import logger

    from app.services.sheets_client import explain_sync_error, get_outsource_tab_content

    try:
        content = await get_outsource_tab_content(gid)
    except LookupError:
        raise HTTPException(status_code=404, detail="Такой вкладки нет в таблице «Бюджет Аутсорса»")
    except Exception as exc:
        logger.warning("sheets_sync: не удалось прочитать вкладку gid={} — {}", gid, exc)
        raise HTTPException(status_code=502, detail=explain_sync_error(exc))
    if content is None:
        raise HTTPException(status_code=503, detail="Доступ к Google Таблицам не настроен")
    return content


@router.get("/outsource-budget/history", response_model=list[OutsourceBudgetOut])
async def outsource_budget_history(
    client_name: str,
    work_name: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    query = (
        select(OutsourceBudgetSnapshot)
        .where(
            OutsourceBudgetSnapshot.client_name == client_name,
            OutsourceBudgetSnapshot.work_name == work_name,
        )
        .order_by(OutsourceBudgetSnapshot.valid_from)
    )
    result = await db.execute(query)
    return result.scalars().all()


@router.get("/services-budget", response_model=list[ServiceBudgetOut])
async def list_services_budget(
    period: date | None = None,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    query = select(ServiceBudgetSnapshot).where(ServiceBudgetSnapshot.valid_to.is_(None))
    if period:
        query = query.where(ServiceBudgetSnapshot.period == period)
    # порядок строк — как в листе
    query = query.order_by(ServiceBudgetSnapshot.period.desc(), ServiceBudgetSnapshot.source_row_number)
    result = await db.execute(query)
    return result.scalars().all()


@router.get("/services-budget/tabs", response_model=OutsourceBudgetTabsOut)
async def services_budget_tabs(_=Depends(get_current_user)):
    """Вкладки «Бюджета сервисов» с gid — ссылка на месяц ведёт прямо на его вкладку."""
    from loguru import logger

    from app.services.sheets_client import get_services_budget_tabs

    try:
        tabs = await get_services_budget_tabs()
    except Exception as exc:
        logger.warning("sheets_sync: не удалось получить вкладки Бюджета сервисов — {}", exc)
        return OutsourceBudgetTabsOut(configured=True, tabs=[])
    return OutsourceBudgetTabsOut(configured=tabs is not None, tabs=tabs or [])


@router.get("/services-budget/history", response_model=list[ServiceBudgetOut])
async def services_budget_history(
    service_name: str,
    description: str | None = None,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    query = select(ServiceBudgetSnapshot).where(ServiceBudgetSnapshot.service_name == service_name)
    # без описания в источнике — NULL в БД, поэтому IS NULL, а не == ''
    if description:
        query = query.where(ServiceBudgetSnapshot.description == description)
    else:
        query = query.where(ServiceBudgetSnapshot.description.is_(None))
    result = await db.execute(query.order_by(ServiceBudgetSnapshot.valid_from))
    return result.scalars().all()


@router.get("/company-pnl", response_model=list[CompanyPnlOut])
async def list_company_pnl(
    period: date | None = None,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """P&L-дашборд компании за месяц ("PNL тест", вкладка вида "Август_26")
    — «длинный» формат, порядок строк — по source_row_number, чтобы фронт
    показывал секции/метрики в том же порядке, что и в исходном листе."""
    query = select(CompanyPnlSnapshot).where(CompanyPnlSnapshot.valid_to.is_(None))
    if period:
        query = query.where(CompanyPnlSnapshot.period == period)
    query = query.order_by(CompanyPnlSnapshot.period.desc(), CompanyPnlSnapshot.source_row_number)
    result = await db.execute(query)
    return result.scalars().all()


@router.get("/company-pnl/history", response_model=list[CompanyPnlOut])
async def company_pnl_history(
    section: str,
    metric_label: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    query = (
        select(CompanyPnlSnapshot)
        .where(
            CompanyPnlSnapshot.section == section,
            CompanyPnlSnapshot.metric_label == metric_label,
        )
        .order_by(CompanyPnlSnapshot.valid_from)
    )
    result = await db.execute(query)
    return result.scalars().all()


# ── журнал изменений по всей странице (#43) ───────────────────────────────

_JOURNAL = {
    "outstaff": (OutstaffPnlSnapshot, ("specialist_name", "project", "stack"), ("specialist_name", "project")),
    "outsource": (OutsourceBudgetSnapshot, ("client_name", "work_name"), ("client_name", "work_name")),
    "company": (CompanyPnlSnapshot, ("section", "metric_label"), ("section", "metric_label")),
}
_JOURNAL_SKIP = {
    "id", "valid_from", "valid_to", "last_seen_at", "created_at", "parse_warnings", "content_hash",
    "dedup_seq", "source_row_number", "source_tab",
}


class JournalChange(BaseModel):
    at: datetime
    label: str
    period: date
    kind: str  # changed | removed
    field: str | None = None
    old_value: str | None = None
    new_value: str | None = None


def build_journal(versions: list, key_cols: tuple, label_cols: tuple, value_cols: list[str]) -> list[dict]:
    """Изменения между соседними версиями одной строки (ключ + период): поле, было -> стало.
    Пропавшая из таблицы строка (версия закрыта без преемника) — отдельная запись."""
    groups: dict[tuple, list] = {}
    for v in versions:
        groups.setdefault((*(getattr(v, c) for c in key_cols), v.period, getattr(v, "dedup_seq", 0)), []).append(v)
    changes: list[dict] = []
    for chain in groups.values():
        chain.sort(key=lambda v: v.valid_from)
        label = " · ".join(str(getattr(chain[0], c) or "") for c in label_cols)
        for prev, nxt in zip(chain, chain[1:]):
            for col in value_cols:
                old, new = getattr(prev, col), getattr(nxt, col)
                if old is None and new is None:
                    continue
                if (old is None) != (new is None) or str(old) != str(new):
                    try:
                        if old is not None and new is not None and abs(float(old) - float(new)) < 1e-6:
                            continue
                    except (TypeError, ValueError):
                        pass
                    changes.append({"at": nxt.valid_from, "label": label, "period": nxt.period, "kind": "changed",
                                    "field": col, "old_value": None if old is None else str(old),
                                    "new_value": None if new is None else str(new)})
        last = chain[-1]
        if last.valid_to is not None:
            changes.append({"at": last.valid_to, "label": label, "period": last.period, "kind": "removed",
                            "field": None, "old_value": None, "new_value": None})
    changes.sort(key=lambda c: c["at"], reverse=True)
    return changes


@router.get("/journal", response_model=list[JournalChange])
async def journal(
    source: Literal["outstaff", "outsource", "company"],
    limit: int = 300,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """Журнал изменений по странице: что менялось в таблицах бухгалтера между синхронизациями."""
    model, key_cols, label_cols = _JOURNAL[source]
    value_cols = [c.name for c in model.__table__.columns if c.name not in _JOURNAL_SKIP and c.name != "period" and c.name not in key_cols]
    versions = (await db.execute(select(model))).scalars().all()
    return build_journal(versions, key_cols, label_cols, value_cols)[: min(max(limit, 1), 1000)]

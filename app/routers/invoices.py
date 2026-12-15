"""Счета и дебиторка из Jira: сводка, список, ручной синк.

Источник — задачи типа Invoice (проект DOC); модуль синхронизации `invoices`
(кнопка и автосинк как у остальных модулей, #22). Читают admin и accountant,
запускает синк admin.
"""

from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user, require_admin
from app.config import get_settings
from app.db.database import get_db
from app.models import JiraInvoice
from app.services.jira_invoices import GROUP_LABELS, data_freshness, summarize, sync_invoices

router = APIRouter(prefix="/api/invoices", tags=["invoices"])


class InvoiceOut(BaseModel):
    issue_key: str
    url: str
    summary: str
    status: str
    status_group: str
    group_label: str
    amount_rub: float | None
    amount_mismatch: bool
    contract_type: str | None
    client_name: str | None
    client_source: str | None
    contract_key: str | None
    document_management: str | None
    created_jira: datetime | None
    ready_at: datetime | None
    waiting_since: datetime | None
    paid_at: datetime | None
    days_waiting: int | None
    status_history: list | None


class InvoiceStatus(BaseModel):
    configured: bool
    total: int
    last_synced_at: datetime | None


def _url(key: str) -> str:
    return f"{get_settings().jira_base_url.rstrip('/')}/browse/{key}"


def _out(inv: JiraInvoice) -> InvoiceOut:
    days = None
    if inv.status_group == "waiting":
        since = inv.waiting_since or inv.created_jira
        days = max((date.today() - since.date()).days, 0) if since else None
    return InvoiceOut(
        issue_key=inv.issue_key,
        url=_url(inv.issue_key),
        summary=inv.summary,
        status=inv.status,
        status_group=inv.status_group,
        group_label=GROUP_LABELS.get(inv.status_group, inv.status_group),
        amount_rub=float(inv.amount_rub) if inv.amount_rub is not None else None,
        amount_mismatch=inv.amount_mismatch,
        contract_type=inv.contract_type,
        client_name=inv.client_name,
        client_source=inv.client_source,
        contract_key=inv.contract_key,
        document_management=inv.document_management,
        created_jira=inv.created_jira,
        ready_at=inv.ready_at,
        waiting_since=inv.waiting_since,
        paid_at=inv.paid_at,
        days_waiting=days,
        status_history=inv.status_history,
    )


@router.get("/status", response_model=InvoiceStatus)
async def status(db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    total = (await db.execute(select(func.count()).select_from(JiraInvoice))).scalar_one()
    last = (await db.execute(select(func.max(JiraInvoice.synced_at)))).scalar_one_or_none()
    return InvoiceStatus(configured=bool(get_settings().jira_api_token), total=total, last_synced_at=last)


@router.get("/summary")
async def summary(db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    rows = (await db.execute(select(JiraInvoice))).scalars().all()
    data = [
        {
            "status_group": r.status_group,
            "amount_rub": r.amount_rub,
            "client_name": r.client_name,
            "waiting_since": r.waiting_since,
            "created_jira": r.created_jira,
            "paid_at": r.paid_at,
        }
        for r in rows
    ]
    return {**summarize(data), "freshness": data_freshness(data)}


@router.get("/", response_model=list[InvoiceOut])
async def list_invoices(
    status_group: str | None = None,
    client: str | None = None,
    q: str | None = None,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    query = select(JiraInvoice).order_by(JiraInvoice.created_jira.desc().nullslast())
    if status_group:
        query = query.where(JiraInvoice.status_group == status_group)
    if client == "__none__":
        query = query.where(JiraInvoice.client_name.is_(None))
    elif client:
        query = query.where(JiraInvoice.client_name == client)
    if q:
        like = f"%{q.strip()}%"
        query = query.where(
            JiraInvoice.summary.ilike(like) | JiraInvoice.issue_key.ilike(like) | JiraInvoice.client_name.ilike(like)
        )
    return [_out(r) for r in (await db.execute(query.limit(2000))).scalars().all()]


@router.post("/sync")
async def sync(full: bool = Body(False, embed=True), _=Depends(require_admin)):
    """Синхронный запуск (десятки секунд при полном обходе). full=True — все счета."""
    try:
        result = await sync_invoices(full=full)
    except Exception as exc:  # noqa: BLE001
        from app.services.jira_client import explain_jira_error

        raise HTTPException(status_code=502, detail=explain_jira_error(exc))
    if result.get("skipped"):
        raise HTTPException(status_code=503, detail="Токен Jira не настроен")
    return result

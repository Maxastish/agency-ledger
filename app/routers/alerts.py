"""Уведомления о сбоях синхронизации — баннер для администратора (#6)."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require_admin
from app.db.database import get_db
from app.models import SyncAlert
from app.services.alerts import module_label, smtp_configured

router = APIRouter(prefix="/api/alerts", tags=["alerts"])


class AlertOut(BaseModel):
    id: uuid.UUID
    module: str
    module_label: str
    message: str
    first_seen_at: datetime
    last_seen_at: datetime
    occurrences: int


class AlertsOut(BaseModel):
    email_configured: bool
    alerts: list[AlertOut]


@router.get("/", response_model=AlertsOut)
async def list_alerts(db: AsyncSession = Depends(get_db), _=Depends(require_admin)):
    rows = (
        await db.execute(
            select(SyncAlert).where(SyncAlert.resolved_at.is_(None)).order_by(SyncAlert.last_seen_at.desc())
        )
    ).scalars().all()
    return AlertsOut(
        email_configured=smtp_configured(),
        alerts=[
            AlertOut(
                id=r.id, module=r.module, module_label=module_label(r.module), message=r.message,
                first_seen_at=r.first_seen_at, last_seen_at=r.last_seen_at, occurrences=r.occurrences,
            )
            for r in rows
        ],
    )


@router.post("/{alert_id}/dismiss")
async def dismiss(alert_id: uuid.UUID, db: AsyncSession = Depends(get_db), _=Depends(require_admin)):
    row = await db.get(SyncAlert, alert_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Уведомление не найдено")
    if row.resolved_at is None:
        row.resolved_at = datetime.utcnow()
        await db.commit()
    return {"ok": True}

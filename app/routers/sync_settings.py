"""Настройки автосинхронизации по модулям: список и переключатель.

Ручной запуск у модулей остаётся прежним (`POST /api/jira-sync/run`,
`POST /api/sheets-sync/run` с `source`); здесь только то, включён ли ночной
прогон. По умолчанию выключен (миграция 013).
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user, require_admin
from app.db.database import get_db
from app.models import SyncSetting
from app.services.sync_schedule import MODULES

router = APIRouter(prefix="/api/sync-settings", tags=["sync-settings"])


class SyncSettingOut(BaseModel):
    module: str
    label: str
    auto_enabled: bool
    updated_at: datetime | None = None


class SyncSettingUpdate(BaseModel):
    auto_enabled: bool


@router.get("/", response_model=list[SyncSettingOut])
async def list_settings(db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    rows = (await db.execute(select(SyncSetting))).scalars().all()
    by_module = {r.module: r for r in rows}
    return [
        SyncSettingOut(
            module=module,
            label=meta["label"],
            auto_enabled=bool(by_module[module].auto_enabled) if module in by_module else False,
            updated_at=by_module[module].updated_at if module in by_module else None,
        )
        for module, meta in MODULES.items()
    ]


@router.put("/{module}", response_model=SyncSettingOut)
async def update_setting(
    module: str,
    body: SyncSettingUpdate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    if module not in MODULES:
        raise HTTPException(status_code=404, detail="Неизвестный модуль синхронизации")
    row = await db.get(SyncSetting, module)
    if row is None:
        row = SyncSetting(module=module, auto_enabled=body.auto_enabled)
        db.add(row)
    else:
        row.auto_enabled = body.auto_enabled
        row.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(row)
    return SyncSettingOut(
        module=module, label=MODULES[module]["label"], auto_enabled=row.auto_enabled, updated_at=row.updated_at
    )

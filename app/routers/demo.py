"""Демо-режим сайта (#70, #71): наполняет пустые разделы условными данными, чтобы показать, как всё работает.

Статус видят все роли (в левой панели), включать и выключать может только admin. Демо — помеченные записи
(сотрудники «ДЕМО …», налоговые ставки с пометкой), выключение удаляет только их — настоящие данные не затрагиваются."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app import demo_seed
from app.auth import get_current_user, require_admin
from app.db.database import get_db

router = APIRouter(prefix="/api/demo", tags=["demo"])


@router.get("/")
async def demo_status(db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    """Включён ли демо-режим и за какой месяц демо-данные."""
    return await demo_seed.status(db)


@router.post("/")
async def demo_enable(db: AsyncSession = Depends(get_db), _=Depends(require_admin)):
    try:
        await demo_seed.seed(db)
    except demo_seed.DemoConflict as e:
        raise HTTPException(status_code=409, detail=str(e))
    return await demo_seed.status(db)


@router.delete("/")
async def demo_disable(db: AsyncSession = Depends(get_db), _=Depends(require_admin)):
    removed = await demo_seed.remove(db)
    return {"removed": removed, **await demo_seed.status(db)}

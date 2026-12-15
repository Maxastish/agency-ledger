"""Bootstrap первого admin-пользователя из ADMIN_EMAIL/ADMIN_PASSWORD.

Идемпотентно — если такой email уже есть, ничего не делает. Без
ADMIN_EMAIL/ADMIN_PASSWORD в .env просто пропускается (например, локальная
разработка без реальных данных).
"""

from __future__ import annotations

from loguru import logger
from sqlalchemy import select

from app.auth import hash_password
from app.config import get_settings
from app.db.database import AsyncSessionLocal
from app.models import User


async def bootstrap_admin() -> None:
    settings = get_settings()
    if not settings.admin_email or not settings.admin_password:
        logger.info("create_admin: ADMIN_EMAIL/ADMIN_PASSWORD не заданы, bootstrap пропущен")
        return

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(User).where(User.email == settings.admin_email))
        if result.scalar_one_or_none():
            return

        db.add(
            User(
                email=settings.admin_email,
                hashed_password=hash_password(settings.admin_password),
                full_name=settings.admin_name,
                role="admin",
                is_active=True,
            )
        )
        await db.commit()
        logger.info("create_admin: создан admin-пользователь {}", settings.admin_email)

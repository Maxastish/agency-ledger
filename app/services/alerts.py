"""Уведомления о сбоях ночной синхронизации (#6): баннер в приложении + письмо.

Раньше сбой ночного прогона был виден только в интерфейсе, в памяти процесса
(терялся при деплое) — 14.10.2026 синхронизация Jira несколько дней падала с 401
незамеченной. Теперь сбой фиксируется в БД (`sync_alerts`):

- пока он не исчез, админ видит баннер на любой странице (кнопка «Скрыть»);
- следующий успешный прогон модуля закрывает уведомление сам;
- письмо уходит при первом сбое, при смене причины и не чаще раза в сутки при
  повторах — не заваливает почту каждую ночь; без SMTP-настроек письмо
  пропускается (баннер работает всегда).
"""

from __future__ import annotations

import asyncio
import smtplib
from datetime import datetime, timedelta
from email.message import EmailMessage

from loguru import logger
from sqlalchemy import select

from app.config import get_settings
from app.db.database import AsyncSessionLocal
from app.models import SyncAlert

EMAIL_REPEAT_AFTER = timedelta(hours=24)


def smtp_configured() -> bool:
    s = get_settings()
    return bool(s.smtp_host and s.alert_email_to and s.smtp_from)


def _send_email_blocking(subject: str, body: str) -> None:
    s = get_settings()
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = s.smtp_from
    msg["To"] = s.alert_email_to
    msg.set_content(body)
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20) as smtp:
        if s.smtp_starttls:
            smtp.starttls()
        if s.smtp_user:
            smtp.login(s.smtp_user, s.smtp_password)
        smtp.send_message(msg)


async def send_email(subject: str, body: str) -> bool:
    """Письмо админу. Никогда не бросает исключений: сбой почты не должен ломать синк."""
    if not smtp_configured():
        logger.info("alerts: SMTP не настроен, письмо пропущено ({})", subject)
        return False
    try:
        await asyncio.to_thread(_send_email_blocking, subject, body)
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("alerts: не удалось отправить письмо — {}", exc)
        return False


def module_label(module: str) -> str:
    from app.services.sync_schedule import MODULES

    return MODULES.get(module, {}).get("label", module)


async def notify_failure(module: str, message: str, now: datetime | None = None) -> dict:
    """Записать сбой модуля и при необходимости отправить письмо."""
    now = now or datetime.utcnow()
    send = False
    async with AsyncSessionLocal() as db:
        alert = (
            await db.execute(
                select(SyncAlert).where(SyncAlert.module == module, SyncAlert.resolved_at.is_(None))
            )
        ).scalar_one_or_none()
        if alert is None:
            alert = SyncAlert(
                module=module, message=message, first_seen_at=now, last_seen_at=now, occurrences=1
            )
            db.add(alert)
            send = True
        else:
            changed = alert.message != message
            alert.message = message
            alert.last_seen_at = now
            alert.occurrences += 1
            send = changed or alert.emailed_at is None or now - alert.emailed_at >= EMAIL_REPEAT_AFTER
        await db.commit()
        alert_id = alert.id

    emailed = False
    if send:
        label = module_label(module)
        emailed = await send_email(
            f"AgencyLedger: сбой синхронизации — {label}",
            f"Модуль «{label}» не отработал ночью.\n\nПричина: {message}\n\n"
            f"Время (UTC): {now:%d.%m.%Y %H:%M}\n"
            "Сообщение останется в приложении (баннер) до следующего успешного прогона "
            "или пока администратор его не скроет.",
        )
        if emailed:
            async with AsyncSessionLocal() as db:
                row = await db.get(SyncAlert, alert_id)
                if row is not None:
                    row.emailed_at = now
                    await db.commit()
    return {"module": module, "emailed": emailed, "email_wanted": send}


async def resolve_module(module: str, now: datetime | None = None) -> int:
    """Успешный прогон модуля закрывает его открытые уведомления."""
    now = now or datetime.utcnow()
    async with AsyncSessionLocal() as db:
        rows = (
            await db.execute(
                select(SyncAlert).where(SyncAlert.module == module, SyncAlert.resolved_at.is_(None))
            )
        ).scalars().all()
        for row in rows:
            row.resolved_at = now
        await db.commit()
        return len(rows)

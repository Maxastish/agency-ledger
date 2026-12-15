"""Автосинхронизация по модулям: что включено, и ночные запуски только включённых.

Модуль — единица, которой пользователь управляет в интерфейсе (кнопка
«Синхронизировать» и переключатель «Автоматически»). Один модуль может
обслуживаться несколькими источниками: «P&L компании» включает и «Сервисы»,
которые живут внутри него.
"""

from __future__ import annotations

from loguru import logger
from sqlalchemy import select

from app.db.database import AsyncSessionLocal
from app.models import SyncSetting

# module -> (подпись, источники run_sheets_sync; пусто — это Jira)
MODULES: dict[str, dict] = {
    "jira_hours": {"label": "Часы из Jira", "sources": []},
    "outstaff": {"label": "Аутстафф", "sources": ["outstaff_pnl"]},
    "outsource": {"label": "Аутсорс", "sources": ["outsource_budget", "outsource_projects"]},
    "company_pnl": {"label": "P&L компании", "sources": ["company_pnl", "services_budget"]},
    "invoices": {"label": "Счета (Jira)", "sources": []},
    "jira_developers": {"label": "Ставки из Jira", "sources": []},
}


async def enabled_modules() -> set[str]:
    async with AsyncSessionLocal() as db:
        rows = await db.execute(select(SyncSetting.module).where(SyncSetting.auto_enabled.is_(True)))
        return {m for (m,) in rows.all() if m in MODULES}


async def run_scheduled_jira() -> dict:
    """Ночной прогон Jira — только если модуль «Часы из Jira» включён."""
    if "jira_hours" not in await enabled_modules():
        logger.info("sync_schedule: автосинк Jira выключен, ночной прогон пропущен")
        return {"skipped": True, "reason": "auto_disabled"}
    from app.services.alerts import notify_failure, resolve_module
    from app.services.jira_client import run_nightly_sync

    result = await run_nightly_sync()
    if isinstance(result, dict) and result.get("error"):
        await notify_failure("jira_hours", result["error"])
    elif isinstance(result, dict) and not result.get("skipped"):
        await resolve_module("jira_hours")
    return result


async def run_scheduled_sheets() -> dict:
    """Ночной прогон Google-таблиц — только для включённых модулей."""
    from app.services.sheets_client import run_sheets_sync

    enabled = await enabled_modules()
    from app.services.alerts import notify_failure, resolve_module

    results: dict[str, dict] = {}
    for module, meta in MODULES.items():
        if module not in enabled or not meta["sources"]:
            continue
        module_results: dict[str, dict] = {}
        for source in meta["sources"]:
            partial = await run_sheets_sync(source=source, nightly=True)
            module_results.update(partial if isinstance(partial, dict) else {})
        results.update(module_results)
        failures = [
            f"{src}: {res.get('error')}"
            for src, res in module_results.items()
            if isinstance(res, dict) and res.get("ok") is False
        ]
        if failures:
            await notify_failure(module, "; ".join(failures))
        elif module_results and not module_results.get("skipped"):
            await resolve_module(module)
    if not results:
        logger.info("sync_schedule: автосинк Google-таблиц выключен во всех модулях, ночной прогон пропущен")
        return {"skipped": True, "reason": "auto_disabled"}
    return results


async def run_scheduled_invoices() -> dict:
    """Ночной прогон счетов из Jira — только если модуль «Счета» включён."""
    if "invoices" not in await enabled_modules():
        logger.info("sync_schedule: автосинк счетов выключен, ночной прогон пропущен")
        return {"skipped": True, "reason": "auto_disabled"}
    from app.services.alerts import notify_failure, resolve_module
    from app.services.jira_client import explain_jira_error
    from app.services.jira_invoices import sync_invoices

    try:
        result = await sync_invoices(full=False)
    except Exception as exc:  # noqa: BLE001
        message = explain_jira_error(exc)
        logger.error("sync_schedule: сбой синхронизации счетов — {} ({!r})", message, exc)
        await notify_failure("invoices", message)
        return {"error": message}
    if not result.get("skipped"):
        await resolve_module("invoices")
    return result


async def run_scheduled_developers() -> dict:
    """Ночной прогон разработчиков и ставок из Jira — только если модуль включён."""
    if "jira_developers" not in await enabled_modules():
        logger.info("sync_schedule: автосинк разработчиков Jira выключен, ночной прогон пропущен")
        return {"skipped": True, "reason": "auto_disabled"}
    from app.services.alerts import notify_failure, resolve_module
    from app.services.jira_client import explain_jira_error
    from app.services.jira_developers import sync_developers

    try:
        result = await sync_developers()
    except Exception as exc:  # noqa: BLE001
        message = explain_jira_error(exc)
        logger.error("sync_schedule: сбой синхронизации разработчиков — {} ({!r})", message, exc)
        await notify_failure("jira_developers", message)
        return {"error": message}
    if not result.get("skipped"):
        await resolve_module("jira_developers")
    return result

"""
Management Service — точка входа.

Отдельное приложение для управленческого учёта (штатное расписание,
начисления, часы из Jira). Не имеет доступа к БД основной платформы.
Авторизация — своя (см. app/auth.py), не переиспользует service-auth
основной платформы (отказались от этого 01.09.2026 — см. CLAUDE.md).
"""

from contextlib import asynccontextmanager

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger

from app.db.database import check_postgres
from app.routers import absences, alerts, demo, statements, auth, jira_developers, employees, employment_periods, tax_rules, payroll_entries, invoices, jira_sync, outsource_projects, sheets_sync, sync_settings, users

scheduler = AsyncIOScheduler()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Management Service запускается...")

    from app.create_admin import bootstrap_admin
    await bootstrap_admin()

    # ночные прогоны — только для модулей, где автосинк включён (по умолчанию выключен)
    from app.services.sync_schedule import (
        run_scheduled_developers,
        run_scheduled_invoices,
        run_scheduled_jira,
        run_scheduled_sheets,
    )
    scheduler.add_job(
        run_scheduled_jira, "cron", hour=2, minute=0, id="nightly_jira_sync",
    )
    scheduler.add_job(
        run_scheduled_sheets, "cron", hour=3, minute=0, id="nightly_sheets_sync",
    )
    scheduler.add_job(
        run_scheduled_invoices, "cron", hour=2, minute=30, id="nightly_invoices_sync",
    )
    scheduler.add_job(
        run_scheduled_developers, "cron", hour=2, minute=45, id="nightly_developers_sync",
    )
    scheduler.start()
    logger.info("Management Service запущен")
    yield

    scheduler.shutdown()


app = FastAPI(
    title="AgencyLedger API",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url=None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(employees.router)
app.include_router(employment_periods.router)
app.include_router(tax_rules.router)
app.include_router(payroll_entries.router)
app.include_router(jira_sync.router)
app.include_router(sheets_sync.router)
app.include_router(outsource_projects.router)
app.include_router(invoices.router)
app.include_router(sync_settings.router)
app.include_router(alerts.router)
app.include_router(jira_developers.router)
app.include_router(absences.router)
app.include_router(statements.router)
app.include_router(demo.router)


@app.get("/health/live")
async def health_live():
    return {"status": "ok"}


@app.get("/health/ready")
async def health_ready():
    ok = await check_postgres()
    if not ok:
        from fastapi import Response
        return Response(status_code=503, content='{"postgres": false}')
    return {"postgres": True}

"""Тесты ночного запуска только включённых модулей (app/services/sync_schedule.py)."""

from __future__ import annotations

import asyncio

import pytest

from app.services import sync_schedule


@pytest.fixture(autouse=True)
def _no_alert_storage(monkeypatch):
    """Эти тесты — про выбор модулей и источников, БД уведомлений им не нужна."""
    async def _noop(*args, **kwargs):
        return None

    monkeypatch.setattr("app.services.alerts.notify_failure", _noop)
    monkeypatch.setattr("app.services.alerts.resolve_module", _noop)


def _enabled(monkeypatch, modules: set[str]):
    async def fake() -> set[str]:
        return modules

    monkeypatch.setattr(sync_schedule, "enabled_modules", fake)


def test_jira_skipped_when_module_disabled(monkeypatch):
    _enabled(monkeypatch, set())
    called = []

    async def fake_run():
        called.append(1)
        return {"touched": 0}

    monkeypatch.setattr("app.services.jira_client.run_nightly_sync", fake_run)
    result = asyncio.run(sync_schedule.run_scheduled_jira())
    assert result == {"skipped": True, "reason": "auto_disabled"}
    assert called == []


def test_jira_runs_when_module_enabled(monkeypatch):
    _enabled(monkeypatch, {"jira_hours"})

    async def fake_run():
        return {"touched": 3}

    monkeypatch.setattr("app.services.jira_client.run_nightly_sync", fake_run)
    assert asyncio.run(sync_schedule.run_scheduled_jira()) == {"touched": 3}


def test_sheets_runs_only_enabled_modules_with_all_their_sources(monkeypatch):
    _enabled(monkeypatch, {"company_pnl", "outstaff"})
    calls = []

    async def fake_sync(year=None, source=None, tab=None, nightly=None):
        calls.append((source, nightly))
        return {source: {"ok": True, "stats": {}}}

    monkeypatch.setattr("app.services.sheets_client.run_sheets_sync", fake_sync)
    result = asyncio.run(sync_schedule.run_scheduled_sheets())
    assert sorted(calls) == [
        ("company_pnl", True),
        ("outstaff_pnl", True),
        ("services_budget", True),  # «Сервисы» живут внутри модуля «P&L компании»
    ]
    assert set(result) == {"company_pnl", "outstaff_pnl", "services_budget"}


def test_sheets_skipped_when_nothing_enabled(monkeypatch):
    _enabled(monkeypatch, {"jira_hours"})  # Jira не затрагивает Google-таблицы
    called = []

    async def fake_sync(**kwargs):
        called.append(kwargs)
        return {}

    monkeypatch.setattr("app.services.sheets_client.run_sheets_sync", fake_sync)
    assert asyncio.run(sync_schedule.run_scheduled_sheets()) == {"skipped": True, "reason": "auto_disabled"}
    assert called == []


def test_modules_cover_all_default_rows():
    assert set(sync_schedule.MODULES) == {"jira_hours", "outstaff", "outsource", "company_pnl", "invoices", "jira_developers"}

"""Уведомления о сбоях ночной синхронизации (#6): баннер (БД) и письмо."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select


def _run(coro):
    return asyncio.run(coro)


SMTP_ON = SimpleNamespace(
    smtp_host="smtp.example.com", smtp_port=587, smtp_user="u", smtp_password="p",
    smtp_from="finance@example.com", smtp_starttls=True, alert_email_to="admin@example.com",
)
SMTP_OFF = SimpleNamespace(
    smtp_host="", smtp_port=587, smtp_user="", smtp_password="", smtp_from="", smtp_starttls=True, alert_email_to="",
)


@pytest.fixture()
def alerts_env(app_client, monkeypatch):
    """БД тестовая, SMTP подменён: письма не уходят, а считаются."""
    sent: list[tuple] = []
    state = {"settings": SMTP_ON}

    monkeypatch.setattr("app.services.alerts.AsyncSessionLocal", app_client.session_factory)
    monkeypatch.setattr("app.services.alerts.get_settings", lambda: state["settings"])
    monkeypatch.setattr(
        "app.services.alerts._send_email_blocking", lambda subject, body: sent.append((subject, body))
    )
    return SimpleNamespace(sent=sent, state=state, sessions=app_client.session_factory)


def _alerts(env):
    from app.models import SyncAlert

    async def go():
        async with env.sessions() as db:
            return (await db.execute(select(SyncAlert).order_by(SyncAlert.first_seen_at))).scalars().all()

    return _run(go())


def test_first_failure_creates_alert_and_sends_email(alerts_env):
    from app.services.alerts import notify_failure

    out = _run(notify_failure("jira_hours", "Jira отклонила токен (401)"))
    assert out["emailed"] is True and len(alerts_env.sent) == 1
    assert "Часы из Jira" in alerts_env.sent[0][0]

    (alert,) = _alerts(alerts_env)
    assert alert.module == "jira_hours" and alert.occurrences == 1 and alert.resolved_at is None
    assert alert.emailed_at is not None


def test_repeated_failure_does_not_spam_email(alerts_env):
    from app.services.alerts import notify_failure

    now = datetime(2026, 10, 15, 3, 0)
    _run(notify_failure("outsource", "Таблица недоступна", now=now))
    again = _run(notify_failure("outsource", "Таблица недоступна", now=now + timedelta(hours=24 * 0 + 5)))
    assert again["email_wanted"] is False and len(alerts_env.sent) == 1
    assert _alerts(alerts_env)[0].occurrences == 2

    # причина сменилась — письмо снова
    changed = _run(notify_failure("outsource", "Нет доступа к файлу", now=now + timedelta(hours=6)))
    assert changed["email_wanted"] is True and len(alerts_env.sent) == 2

    # через сутки — напоминание о том же сбое
    reminder = _run(notify_failure("outsource", "Нет доступа к файлу", now=now + timedelta(hours=40)))
    assert reminder["email_wanted"] is True and len(alerts_env.sent) == 3
    assert len(_alerts(alerts_env)) == 1                      # одно открытое уведомление на модуль


def test_without_smtp_alert_is_recorded_but_no_email(alerts_env):
    from app.services.alerts import notify_failure, smtp_configured

    alerts_env.state["settings"] = SMTP_OFF
    assert smtp_configured() is False
    out = _run(notify_failure("company_pnl", "Вкладка не читается"))
    assert out["emailed"] is False and alerts_env.sent == []
    assert len(_alerts(alerts_env)) == 1                       # баннер работает и без почты


def test_email_failure_never_breaks_sync(alerts_env, monkeypatch):
    from app.services.alerts import notify_failure

    def boom(subject, body):
        raise ConnectionRefusedError("smtp down")

    monkeypatch.setattr("app.services.alerts._send_email_blocking", boom)
    out = _run(notify_failure("jira_hours", "сбой"))
    assert out["emailed"] is False
    assert _alerts(alerts_env)[0].emailed_at is None           # не отправлено — повторим позже


def test_successful_run_resolves_open_alert(alerts_env):
    from app.services.alerts import notify_failure, resolve_module

    _run(notify_failure("invoices", "Jira недоступна (503)"))
    assert _run(resolve_module("invoices")) == 1
    assert _alerts(alerts_env)[0].resolved_at is not None
    assert _run(resolve_module("invoices")) == 0               # повторно закрывать нечего


def test_new_failure_after_resolution_opens_new_alert(alerts_env):
    from app.services.alerts import notify_failure, resolve_module

    _run(notify_failure("jira_hours", "сбой 1"))
    _run(resolve_module("jira_hours"))
    _run(notify_failure("jira_hours", "сбой 2"))
    alerts = _alerts(alerts_env)
    assert len(alerts) == 2 and [a.resolved_at is None for a in alerts] == [False, True]


# ── ночные запуски фиксируют сбои и закрывают их при успехе ──────────────

def test_scheduled_jira_failure_then_success(alerts_env, monkeypatch):
    from app.services import sync_schedule

    async def enabled():
        return {"jira_hours"}

    monkeypatch.setattr(sync_schedule, "enabled_modules", enabled)
    results = iter([{"error": "Jira отклонила токен (401)"}, {"touched": 3}])

    async def fake_run():
        return next(results)

    monkeypatch.setattr("app.services.jira_client.run_nightly_sync", fake_run)

    _run(sync_schedule.run_scheduled_jira())
    open_alerts = [a for a in _alerts(alerts_env) if a.resolved_at is None]
    assert len(open_alerts) == 1 and "401" in open_alerts[0].message

    _run(sync_schedule.run_scheduled_jira())
    assert all(a.resolved_at is not None for a in _alerts(alerts_env))


def test_scheduled_sheets_failure_recorded_per_module(alerts_env, monkeypatch):
    from app.services import sync_schedule

    async def enabled():
        return {"outsource"}

    monkeypatch.setattr(sync_schedule, "enabled_modules", enabled)

    async def fake_sync(year=None, source=None, tab=None, nightly=None):
        if source == "outsource_projects":
            return {source: {"ok": False, "error": "«Альфа Ритейл»: нет доступа"}}
        return {source: {"ok": True, "stats": {}}}

    monkeypatch.setattr("app.services.sheets_client.run_sheets_sync", fake_sync)
    _run(sync_schedule.run_scheduled_sheets())

    (alert,) = [a for a in _alerts(alerts_env) if a.resolved_at is None]
    assert alert.module == "outsource" and "нет доступа" in alert.message


def test_scheduled_invoices_exception_is_caught_and_recorded(alerts_env, monkeypatch):
    import httpx

    from app.services import sync_schedule

    async def enabled():
        return {"invoices"}

    monkeypatch.setattr(sync_schedule, "enabled_modules", enabled)

    async def boom(full=False):
        request = httpx.Request("POST", "https://x.atlassian.net/rest/api/3/search/jql")
        raise httpx.HTTPStatusError("401", request=request, response=httpx.Response(401, request=request))

    monkeypatch.setattr("app.services.jira_invoices.sync_invoices", boom)
    result = _run(sync_schedule.run_scheduled_invoices())
    assert "error" in result                                    # исключение не уходит в планировщик
    (alert,) = [a for a in _alerts(alerts_env) if a.resolved_at is None]
    assert alert.module == "invoices" and "токен" in alert.message


# ── API баннера ───────────────────────────────────────────────────────────

def test_alerts_api_admin_only_and_dismiss(app_client, admin_headers, accountant_headers, sync_engine):
    from sqlalchemy.orm import Session

    from app.models import SyncAlert

    with Session(sync_engine) as s:
        alert = SyncAlert(module="jira_hours", message="Jira отклонила токен (401)", occurrences=3)
        s.add(alert)
        s.commit()
        alert_id = str(alert.id)

    assert app_client.get("/api/alerts/", headers=accountant_headers).status_code == 403

    listing = app_client.get("/api/alerts/", headers=admin_headers).json()
    assert [a["module_label"] for a in listing["alerts"]] == ["Часы из Jira"]
    assert listing["alerts"][0]["occurrences"] == 3
    assert listing["email_configured"] is False                # SMTP в тестовом окружении не задан

    assert app_client.post(f"/api/alerts/{alert_id}/dismiss", headers=admin_headers).status_code == 200
    assert app_client.get("/api/alerts/", headers=admin_headers).json()["alerts"] == []
    assert app_client.post(
        "/api/alerts/00000000-0000-0000-0000-000000000000/dismiss", headers=admin_headers
    ).status_code == 404

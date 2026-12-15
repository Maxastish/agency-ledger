"""Синхронизации на подменённых источниках (#8): SCD-2 снэпшоты, Jira-синк, счета.

Без обращения к Google и Jira: HTTP подменяется MockTransport, клиент Jira — заглушкой.
Тесты с БД используют тестовую Postgres (см. tests/conftest.py)."""

from __future__ import annotations

import asyncio
from datetime import date, datetime
from types import SimpleNamespace
from uuid import UUID

import httpx
import pytest
from sqlalchemy import select

PERIOD = date(2026, 8, 1)


def _run(coro):
    return asyncio.run(coro)


# ── снэпшоты Google-таблиц: SCD-2 ─────────────────────────────────────────

def _row(label, bmp, period=PERIOD, section="Аутстафф"):
    from app.services.sheets_client import ParsedRow

    return ParsedRow(
        natural_key=(period, section, label),
        period=period,
        values={"bmp": bmp, "opp": bmp, "fact": bmp, "source_tab": "Август_26"},
        source_row_number=1,
    )


def _snapshot_sync(app_client, rows):
    from app.models import CompanyPnlSnapshot
    from app.services.sheets_client import _sync_snapshot_table

    async def go():
        async with app_client.session_factory() as db:
            stats = await _sync_snapshot_table(db, CompanyPnlSnapshot, rows)
            await db.commit()
            return stats

    return _run(go())


def _snapshots(app_client):
    from app.models import CompanyPnlSnapshot

    async def go():
        async with app_client.session_factory() as db:
            return (await db.execute(select(CompanyPnlSnapshot).order_by(CompanyPnlSnapshot.valid_from))).scalars().all()

    return _run(go())


def test_snapshot_first_run_creates_rows(app_client):
    stats = _snapshot_sync(app_client, [_row("Доход", 100), _row("Расходы", 40)])
    assert stats == {"created": 2, "updated": 0, "unchanged": 0, "closed": 0}


def test_snapshot_unchanged_does_not_grow_history(app_client):
    _snapshot_sync(app_client, [_row("Доход", 100)])
    stats = _snapshot_sync(app_client, [_row("Доход", 100)])
    assert stats == {"created": 0, "updated": 0, "unchanged": 1, "closed": 0}
    assert len(_snapshots(app_client)) == 1


def test_snapshot_change_closes_old_version_and_inserts_new(app_client):
    _snapshot_sync(app_client, [_row("Доход", 100)])
    stats = _snapshot_sync(app_client, [_row("Доход", 150)])
    assert stats["updated"] == 1 and stats["created"] == 0

    rows = _snapshots(app_client)
    assert len(rows) == 2
    old, new = rows
    assert old.valid_to is not None and float(old.bmp) == 100
    assert new.valid_to is None and float(new.bmp) == 150      # текущая версия — единственная открытая


def test_snapshot_disappeared_key_is_closed_but_other_periods_untouched(app_client):
    august, september = date(2026, 8, 1), date(2026, 9, 1)
    _snapshot_sync(app_client, [_row("Доход", 100, august), _row("Расходы", 40, august), _row("Доход", 70, september)])
    # в августе строка «Расходы» исчезла; сентябрь в этом прогоне не встретился вовсе
    stats = _snapshot_sync(app_client, [_row("Доход", 100, august)])
    assert stats["closed"] == 1

    open_rows = [r for r in _snapshots(app_client) if r.valid_to is None]
    labels = {(r.period, r.metric_label) for r in open_rows}
    assert labels == {(august, "Доход"), (september, "Доход")}   # архив сентября не тронут


def test_snapshot_duplicate_keys_get_distinct_sequence(app_client):
    stats = _snapshot_sync(app_client, [_row("Бонусы", 10), _row("Бонусы", 20)])
    assert stats["created"] == 2
    assert sorted(r.dedup_seq for r in _snapshots(app_client)) == [0, 1]


# ── клиент Jira: повторы при ограничении скорости ─────────────────────────

def _jira_client_with(handler):
    from app.services.jira_client import JiraClient

    client = JiraClient("https://example.atlassian.net", "a@b.c", "token")
    client._client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://example.atlassian.net"
    )
    return client


@pytest.fixture()
def no_sleep(monkeypatch):
    async def fast(_seconds):
        return None

    monkeypatch.setattr("app.services.jira_client.asyncio.sleep", fast)


def test_jira_request_retries_on_429_then_succeeds(no_sleep):
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) < 3:
            return httpx.Response(429, headers={"Retry-After": "1"})
        return httpx.Response(200, json={"values": [], "lastPage": True})

    client = _jira_client_with(handler)
    assert _run(client.get_updated_worklog_ids(0)) == []
    assert len(calls) == 3


def test_jira_request_gives_up_after_retries(no_sleep):
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(503)

    client = _jira_client_with(handler)
    with pytest.raises(httpx.HTTPStatusError):
        _run(client.get_updated_worklog_ids(0))
    assert len(calls) == 5   # первая попытка + 4 повтора


def test_jira_401_is_not_retried():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(401)

    client = _jira_client_with(handler)
    with pytest.raises(httpx.HTTPStatusError):
        _run(client.get_updated_worklog_ids(0))
    assert calls == [1]


# ── ночной синк Jira ──────────────────────────────────────────────────────

class FakeJira:
    """Заглушка JiraClient: настраивается через атрибуты класса перед запуском."""
    ids: list = []
    worklogs: list = []
    issues: dict = {}
    boom: Exception | None = None

    def __init__(self, *args, **kwargs):
        pass

    async def aclose(self):
        return None

    since_calls: list = []

    async def get_updated_worklog_ids(self, since_ms):
        type(self).since_calls.append(since_ms)
        if self.boom:
            raise self.boom
        return list(self.ids)

    async def get_worklogs(self, ids):
        return list(self.worklogs)

    async def fetch_issues_concurrently(self, issue_ids, with_issue=False):
        return {i: self.issues[i] for i in issue_ids}

    summaries: dict = {}

    async def search_issues(self, jql, fields, expand=None, page_size=100):
        return [{"key": k, "fields": {"summary": v}} for k, v in self.summaries.items()]


def _patch_jira(monkeypatch, app_client):
    settings = SimpleNamespace(jira_base_url="https://x.atlassian.net", jira_email="a@b.c", jira_api_token="tok")
    monkeypatch.setattr("app.services.jira_client.get_settings", lambda: settings)
    monkeypatch.setattr("app.services.jira_client.JiraClient", FakeJira)
    monkeypatch.setattr("app.services.jira_client.AsyncSessionLocal", app_client.session_factory)
    FakeJira.boom = None
    FakeJira.since_calls = []


def _worklog(issue_id, email, started="2026-08-10T10:00:00.000+0300"):
    return {"issueId": issue_id, "started": started, "author": {"emailAddress": email}}


def _seed_employee(sync_engine, email="ivan@example.com"):
    from sqlalchemy.orm import Session

    from app.models import Employee

    with Session(sync_engine) as s:
        emp = Employee(full_name="Иван Петров", email=email, is_active=True)
        s.add(emp)
        s.commit()
        return emp.id


def test_nightly_sync_aggregates_hours_and_is_idempotent(app_client, sync_engine, monkeypatch):
    from app.models import JiraSyncRun, JiraWorklogDaily, JiraWorklogSync
    from app.services.jira_client import run_nightly_sync

    _patch_jira(monkeypatch, app_client)
    emp_id = _seed_employee(sync_engine)
    FakeJira.ids = [1, 2, 3]
    FakeJira.worklogs = [
        _worklog("10", "ivan@example.com"),
        _worklog("10", "IVAN@example.com", "2026-08-11T10:00:00.000+0300"),
        _worklog("20", "stranger@example.com"),          # не наш сотрудник — молча пропускается
    ]
    FakeJira.issues = {
        "10": ({"key": "ALFA-7", "fields": {"project": {"key": "ALFA"}}}, [
            ("ivan@example.com", date(2026, 8, 10), 2 * 3600),
            ("ivan@example.com", date(2026, 8, 11), 3 * 3600),
            ("other@example.com", date(2026, 8, 10), 8 * 3600),     # чужие часы в той же задаче
        ]),
    }

    first = _run(run_nightly_sync())
    assert first["success"] == 1 and first["errors"] == 0

    async def state():
        async with app_client.session_factory() as db:
            monthly = (await db.execute(select(JiraWorklogSync))).scalars().all()
            daily = (await db.execute(select(JiraWorklogDaily))).scalars().all()
            runs = (await db.execute(select(JiraSyncRun))).scalars().all()
            return monthly, daily, runs

    monthly, daily, runs = _run(state())
    assert len(monthly) == 1 and float(monthly[0].hours) == 5.0 and monthly[0].employee_id == emp_id
    assert monthly[0].jira_project_key == "ALFA" and monthly[0].period == PERIOD
    assert sorted(float(d.hours) for d in daily) == [2.0, 3.0]
    assert len(runs) == 1 and runs[0].success == 1

    _run(run_nightly_sync())          # повтор не удваивает часы
    monthly, daily, runs = _run(state())
    assert float(monthly[0].hours) == 5.0 and len(daily) == 2 and len(runs) == 2


def test_nightly_sync_counts_hours_of_deactivated_employee(app_client, sync_engine, monkeypatch):
    """Часы деактивированного сотрудника по-прежнему тянутся: они затреканы и нужны для выручки."""
    from sqlalchemy.orm import Session

    from app.models import Employee, JiraWorklogSync
    from app.services.jira_client import run_nightly_sync

    _patch_jira(monkeypatch, app_client)
    with Session(sync_engine) as s:
        gone = Employee(full_name="Ушедший Сотрудник", email="gone@example.com", is_active=False)
        s.add(gone)
        s.commit()
        gone_id = gone.id
    FakeJira.ids = [1]
    FakeJira.worklogs = [_worklog("10", "gone@example.com")]
    FakeJira.issues = {
        "10": ({"key": "ALFA-7", "fields": {"project": {"key": "ALFA"}}}, [("gone@example.com", date(2026, 8, 10), 4 * 3600)]),
    }
    assert _run(run_nightly_sync())["success"] == 1

    async def hours():
        async with app_client.session_factory() as db:
            return (await db.execute(select(JiraWorklogSync))).scalars().all()

    rows = _run(hours())
    assert len(rows) == 1 and rows[0].employee_id == gone_id and float(rows[0].hours) == 4.0


def test_import_creates_employees_for_all_authors_inactive_jira_accounts_as_inactive(app_client, monkeypatch):
    """Бывшие сотрудники (аккаунт деактивирован в Jira) тоже заводятся — их часы нужны, но неактивными."""
    from app.models import Employee
    from app.services.jira_client import import_employees_from_worklog_authors

    _patch_jira(monkeypatch, app_client)
    FakeJira.ids = [1, 2]
    FakeJira.worklogs = [
        {"issueId": "1", "started": "2026-08-10T10:00:00.000+0300",
         "author": {"emailAddress": "alive@example.com", "displayName": "Живой Сотрудник", "active": True}},
        {"issueId": "2", "started": "2026-08-10T10:00:00.000+0300",
         "author": {"emailAddress": "gone@example.com", "displayName": "Ушедший Максим", "active": False}},
    ]

    async def run():
        async with app_client.session_factory() as db:
            out = await import_employees_from_worklog_authors(db)
            rows = (await db.execute(select(Employee))).scalars().all()
            return out, {e.email: e.is_active for e in rows}

    out, state = _run(run())
    assert out["created"] == 2
    assert state == {"alive@example.com": True, "gone@example.com": False}


def test_hours_keep_minutes_precision_like_jira(app_client, sync_engine, monkeypatch):
    """1 ч 20 мин — это 1,3333 ч, а не 1,33: на экране часы показываются как в Jira (1:20)."""
    from app.models import JiraWorklogSync
    from app.services.jira_client import run_nightly_sync

    _patch_jira(monkeypatch, app_client)
    _seed_employee(sync_engine)
    FakeJira.ids = [1]
    FakeJira.worklogs = [_worklog("10", "ivan@example.com")]
    FakeJira.issues = {
        "10": ({"key": "ALFA-7", "fields": {"project": {"key": "ALFA"}}}, [
            ("ivan@example.com", date(2026, 8, 10), 80 * 60),            # 1:20
            ("ivan@example.com", date(2026, 8, 11), 25 * 60),            # 0:25
        ]),
    }
    _run(run_nightly_sync())

    async def total():
        async with app_client.session_factory() as db:
            return (await db.execute(select(JiraWorklogSync))).scalars().one().hours

    assert abs(float(_run(total())) - (105 / 60)) < 0.0001              # 1:45 с точностью до секунд


def test_reconcile_removes_deleted_worklogs_and_fixes_changed_hours(app_client, sync_engine, monkeypatch):
    """Удалённый в Jira worklog пропадает из `worklog/updated` — без сверки его час висел бы у нас вечно."""
    from sqlalchemy.orm import Session

    from app.models import JiraWorklogDaily, JiraWorklogSync
    from app.services.jira_client import reconcile_recent_worklogs

    emp_id = _seed_employee(sync_engine)
    sept = date(2026, 9, 1)
    with Session(sync_engine) as s:
        for key, hours in (("ALFA-247", 1.0), ("ALFA-1", 5.0), ("ALFA-2", 3.0)):
            s.add(JiraWorklogSync(employee_id=emp_id, jira_issue_key=key, jira_project_key="ALFA", period=sept, hours=hours))
            s.add(JiraWorklogDaily(employee_id=emp_id, jira_issue_key=key, jira_project_key="ALFA",
                                   work_date=date(2026, 9, 10), hours=hours))
        s.add(JiraWorklogSync(employee_id=emp_id, jira_issue_key="ALFA-OLD", jira_project_key="ALFA",
                              period=date(2026, 5, 1), hours=9.0))        # давний месяц — сверка не трогает
        s.commit()

    FakeJira.issues = {
        "ALFA-247": (None, []),                                                          # worklog удалён
        "ALFA-1": (None, [("ivan@example.com", date(2026, 9, 10), 5 * 3600)]),          # без изменений
        "ALFA-2": (None, [("ivan@example.com", date(2026, 9, 10), 2 * 3600 + 30 * 60)]),  # было 3:00, стало 2:30
    }

    async def run():
        async with app_client.session_factory() as db:
            stats = await reconcile_recent_worklogs(db, FakeJira(), today=date(2026, 10, 16))
            rows = {r.jira_issue_key: float(r.hours) for r in (await db.execute(select(JiraWorklogSync))).scalars().all()}
            days = {d.jira_issue_key: float(d.hours) for d in (await db.execute(select(JiraWorklogDaily))).scalars().all()}
            return stats, rows, days

    stats, rows, days = _run(run())
    assert stats["removed"] == 1 and stats["fixed"] == 1 and stats["checked"] == 3 and stats["errors"] == 0
    assert rows == {"ALFA-1": 5.0, "ALFA-2": 2.5, "ALFA-OLD": 9.0}
    assert days == {"ALFA-1": 5.0, "ALFA-2": 2.5}


def test_manual_run_can_reread_from_given_date(app_client, sync_engine, monkeypatch):
    from datetime import datetime

    from app.services.jira_client import run_nightly_sync

    _patch_jira(monkeypatch, app_client)
    FakeJira.ids = []
    _run(run_nightly_sync(datetime(2026, 8, 1)))
    assert FakeJira.since_calls == [int(datetime(2026, 8, 1, tzinfo=__import__("datetime").timezone.utc).timestamp() * 1000)]


def test_nightly_sync_counts_failed_issue_and_continues(app_client, sync_engine, monkeypatch):
    from app.services.jira_client import run_nightly_sync

    _patch_jira(monkeypatch, app_client)
    _seed_employee(sync_engine)
    FakeJira.ids = [1, 2]
    FakeJira.worklogs = [_worklog("10", "ivan@example.com"), _worklog("20", "ivan@example.com")]
    FakeJira.issues = {
        "10": ({"key": "ALFA-1", "fields": {"project": {"key": "ALFA"}}}, [("ivan@example.com", date(2026, 8, 10), 3600)]),
        "20": httpx.ReadTimeout("таймаут"),   # одна задача не читается
    }
    result = _run(run_nightly_sync())
    assert result["success"] == 1 and result["errors"] == 1


def test_nightly_sync_401_is_explained_and_cleared_by_success(app_client, sync_engine, monkeypatch):
    from app.services import jira_client
    from app.services.jira_client import run_nightly_sync

    _patch_jira(monkeypatch, app_client)
    _seed_employee(sync_engine)
    request = httpx.Request("GET", "https://x.atlassian.net/rest/api/3/worklog/updated")
    FakeJira.boom = httpx.HTTPStatusError("401", request=request, response=httpx.Response(401, request=request))

    result = _run(run_nightly_sync())
    assert "error" in result and "токен" in result["error"]
    assert jira_client._last_error and "JIRA_API_TOKEN" in jira_client._last_error["message"]

    FakeJira.boom = None
    FakeJira.ids, FakeJira.worklogs, FakeJira.issues = [], [], {}
    _run(run_nightly_sync())
    assert jira_client._last_error is None      # успешный прогон сбрасывает ошибку


# ── счета из Jira ─────────────────────────────────────────────────────────

class FakeInvoiceJira:
    invoices: list = []
    contracts: list = []

    def __init__(self, *args, **kwargs):
        pass

    async def aclose(self):
        return None

    async def get_custom_field_ids(self):
        return {}   # поля берутся по запасным id

    async def search_issues(self, jql, fields, expand=None, page_size=100):
        return self.contracts if jql.startswith("key in") else self.invoices


def _invoice_issue(key, status, amount, parent="DOC-9", history=None):
    return {
        "key": key, "id": key.split("-")[1],
        "fields": {
            "summary": f"Счёт {key}", "status": {"name": status}, "parent": {"key": parent},
            "created": "2025-08-01T10:00:00.000+0300", "updated": "2025-09-01T10:00:00.000+0300",
            "customfield_10112": amount, "customfield_10226": amount,
            "customfield_10113": {"value": "OutStaff"}, "customfield_10105": None,
        },
        "changelog": {"histories": history or []},
    }


def test_invoice_sync_loads_derives_client_and_paid_date(app_client, monkeypatch):
    from app.models import JiraInvoice
    from app.services.jira_invoices import sync_invoices

    settings = SimpleNamespace(jira_base_url="https://x.atlassian.net", jira_email="a@b.c", jira_api_token="tok")
    monkeypatch.setattr("app.config.get_settings", lambda: settings)
    monkeypatch.setattr("app.services.jira_client.JiraClient", FakeInvoiceJira)
    monkeypatch.setattr("app.db.database.AsyncSessionLocal", app_client.session_factory)

    FakeInvoiceJira.contracts = [{"key": "DOC-9", "fields": {"summary": 'Договор "БетаСофт"'}}]
    FakeInvoiceJira.invoices = [
        _invoice_issue("DOC-1", "Done", 120000, history=[
            {"created": "2025-09-10T12:00:00.000+0300",
             "items": [{"field": "status", "fromString": "Waiting for Payment", "toString": "Invoice Paid"}]}]),
        _invoice_issue("DOC-2", "Waiting for Payment", 50000, history=[
            {"created": "2025-10-01T09:00:00.000+0300",
             "items": [{"field": "status", "fromString": "Invoice Ready", "toString": "Waiting for Payment"}]}]),
    ]

    first = _run(sync_invoices())
    assert first == {"fetched": 2, "inserted": 2, "updated": 0, "mode": "full"}   # пустая таблица -> полный обход

    async def rows():
        async with app_client.session_factory() as db:
            return {r.issue_key: r for r in (await db.execute(select(JiraInvoice))).scalars().all()}

    data = _run(rows())
    assert data["DOC-1"].status_group == "paid" and data["DOC-1"].paid_at == datetime(2025, 9, 10, 12, 0)
    assert data["DOC-1"].client_name == "БетаСофт" and data["DOC-1"].client_source == "contract_title"
    assert data["DOC-2"].status_group == "waiting" and data["DOC-2"].waiting_since == datetime(2025, 10, 1, 9, 0)
    assert float(data["DOC-2"].amount_rub) == 50000

    second = _run(sync_invoices())             # таблица не пуста -> инкрементальный режим, обновление на месте
    assert second["mode"] == "incremental" and second["inserted"] == 0 and second["updated"] == 2
    assert len(_run(rows())) == 2


# ── курсор Jira-синка (#5) ────────────────────────────────────────────────

def test_cursor_uses_last_clean_run_with_margin():
    from datetime import timedelta, timezone

    from app.services.jira_client import CURSOR_MARGIN, compute_cursor

    now = datetime(2026, 10, 15, 12, 0, tzinfo=timezone.utc)
    started = datetime(2026, 10, 14, 2, 0)          # наивное UTC из БД
    cursor = compute_cursor(started, datetime(2026, 10, 2, 8, 0), now)
    assert cursor == datetime(2026, 10, 14, 2, 0, tzinfo=timezone.utc) - CURSOR_MARGIN
    assert cursor.tzinfo is not None
    # двигается по прогону, а не по последней изменённой записи часов (она на 12 дней старше)
    assert cursor > datetime(2026, 10, 2, tzinfo=timezone.utc) + timedelta(days=10)


def test_cursor_falls_back_to_last_synced_then_default_window():
    from datetime import timedelta, timezone

    from app.services.jira_client import CURSOR_MARGIN, DEFAULT_LOOKBACK_DAYS, compute_cursor

    now = datetime(2026, 10, 15, 12, 0, tzinfo=timezone.utc)
    synced = datetime(2026, 10, 2, 8, 0)
    assert compute_cursor(None, synced, now) == datetime(2026, 10, 2, 8, 0, tzinfo=timezone.utc) - CURSOR_MARGIN
    assert compute_cursor(None, None, now) == now - timedelta(days=DEFAULT_LOOKBACK_DAYS)


def test_cursor_never_older_than_max_lookback():
    from datetime import timedelta, timezone

    from app.services.jira_client import MAX_LOOKBACK_DAYS, compute_cursor

    now = datetime(2026, 10, 15, 12, 0, tzinfo=timezone.utc)
    cursor = compute_cursor(datetime(2020, 1, 1), None, now)
    assert cursor == now - timedelta(days=MAX_LOOKBACK_DAYS)


def test_run_without_changes_advances_cursor_and_failed_run_does_not(app_client, sync_engine, monkeypatch):
    from sqlalchemy.orm import Session

    from app.models import JiraSyncRun
    from app.services.jira_client import _last_sync_cursor, run_nightly_sync

    _patch_jira(monkeypatch, app_client)
    _seed_employee(sync_engine)
    FakeJira.ids, FakeJira.worklogs, FakeJira.issues = [], [], {}    # ничего нового

    _run(run_nightly_sync())
    with Session(sync_engine) as s:
        runs = s.execute(select(JiraSyncRun)).scalars().all()
        assert len(runs) == 1 and runs[0].touched == 0 and runs[0].errors == 0   # «пустой» прогон записан

    async def cursor():
        async with app_client.session_factory() as db:
            return await _last_sync_cursor(db)

    first_cursor = _run(cursor())
    assert first_cursor.tzinfo is not None
    # курсор указывает на только что выполненный прогон (минус запас), а не на «60 дней назад»
    assert (datetime.utcnow().replace(tzinfo=first_cursor.tzinfo) - first_cursor).total_seconds() < 2 * 3600

    # прогон с ошибкой по задаче курсор не двигает
    with Session(sync_engine) as s:
        s.add(JiraSyncRun(started_at=datetime.utcnow(), touched=3, success=2, errors=1))
        s.commit()
    assert _run(cursor()) == first_cursor


def test_nightly_sync_passes_cursor_to_jira(app_client, sync_engine, monkeypatch):
    from app.services.jira_client import run_nightly_sync

    _patch_jira(monkeypatch, app_client)
    FakeJira.ids, FakeJira.worklogs, FakeJira.issues = [], [], {}
    _run(run_nightly_sync())      # первый прогон: окно по умолчанию (60 дней)
    _run(run_nightly_sync())      # второй: от старта первого, а не от «60 дней назад»

    first_since, second_since = FakeJira.since_calls
    assert second_since > first_since
    assert second_since / 1000 > datetime.utcnow().timestamp() - 2 * 3600 - 7200   # не старше пары часов


# ── названия задач (#3) ───────────────────────────────────────────────────

def test_issue_summary_saved_on_sync_and_backfilled_for_old_rows(app_client, sync_engine, monkeypatch):
    from sqlalchemy.orm import Session

    from app.models import JiraWorklogSync
    from app.services.jira_client import run_nightly_sync

    _patch_jira(monkeypatch, app_client)
    emp_id = _seed_employee(sync_engine)
    FakeJira.ids = [1]
    FakeJira.worklogs = [_worklog("10", "ivan@example.com")]
    FakeJira.issues = {
        "10": ({"key": "ALFA-7", "fields": {"project": {"key": "ALFA"}, "summary": "Выгрузка отчётов"}},
               [("ivan@example.com", date(2026, 8, 10), 3600)]),
    }
    # старая строка (до миграции 018): названия нет
    with Session(sync_engine) as s:
        s.add(JiraWorklogSync(employee_id=emp_id, jira_issue_key="ALFA-1", jira_project_key="ALFA",
                              period=date(2026, 7, 1), hours=5))
        s.commit()
    FakeJira.summaries = {"ALFA-1": "Старая задача без названия"}

    _run(run_nightly_sync())

    with Session(sync_engine) as s:
        rows = {r.jira_issue_key: r.issue_summary for r in s.execute(select(JiraWorklogSync)).scalars()}
    assert rows["ALFA-7"] == "Выгрузка отчётов"                 # сохраняется при синке
    assert rows["ALFA-1"] == "Старая задача без названия"        # дозаполнено у прежних строк


def test_worklog_details_api_returns_summary(app_client, admin_headers, sync_engine):
    from sqlalchemy.orm import Session

    from app.models import JiraWorklogSync

    emp_id = _seed_employee(sync_engine)
    with Session(sync_engine) as s:
        s.add(JiraWorklogSync(employee_id=emp_id, jira_issue_key="MEDP-9", jira_project_key="MEDP",
                              period=date(2026, 8, 1), hours=2, issue_summary="Правки по макету"))
        s.commit()
    resp = app_client.get(f"/api/jira-sync/worklogs?employee_id={emp_id}&period=2026-08-01", headers=admin_headers)
    assert resp.status_code == 200
    assert resp.json()[0]["issue_summary"] == "Правки по макету"

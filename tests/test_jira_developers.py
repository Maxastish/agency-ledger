"""Разработчики и ставки из Jira (#38): разбор, подбор под строку проекта, синк, API."""

from __future__ import annotations

import asyncio
from datetime import date, datetime
from types import SimpleNamespace

from sqlalchemy import select

from app.services.jira_developers import (
    match_developer,
    parse_developer,
    project_from_links,
    resolve_field_ids,
    status_group,
)

IDS = {
    "fio": "customfield_10230", "email": "customfield_10232", "role": "customfield_10239",
    "cost": "customfield_10249", "currency": "customfield_10229",
    "period_start": "customfield_10100", "period_end": "customfield_10101",
}


def _issue(key="OP-1", fio="Иван Петров", email="Ivan@Example.com", cost=2500, status="In Progress", project="МаркетПро"):
    links = []
    if project:
        links = [{"type": {"name": "Parent"}, "inwardIssue": {
            "key": "OP-99", "fields": {"summary": project, "issuetype": {"name": "Project"}}}}]
    return {
        "key": key,
        "fields": {
            "summary": f"{fio} (Python)", "status": {"name": status},
            "customfield_10230": fio, "customfield_10232": email, "customfield_10239": "Python",
            "customfield_10249": cost, "customfield_10229": {"value": "RUB"},
            "customfield_10100": "2026-08-01", "customfield_10101": "2026-12-31",
            "assignee": {"displayName": "Иван П."},
            "issuelinks": links, "created": "2026-08-01T10:00:00.000+0300", "updated": "2026-09-01T10:00:00.000+0300",
        },
    }


def test_resolve_field_ids_by_name_with_fallbacks():
    ids = resolve_field_ids({"Developer FIO": "customfield_1", "Resource Period. Date Start": "customfield_7",
                             "Resource Period. Date End": "customfield_8"})
    assert ids["fio"] == "customfield_1"
    assert ids["period_start"] == "customfield_7" and ids["period_end"] == "customfield_8"
    assert ids["cost"] == "customfield_10249"          # не нашли по имени — запасной id


def test_parse_developer_fields_and_project_from_link():
    dev = parse_developer(_issue(), IDS)
    assert dev["full_name"] == "Иван Петров" and dev["email"] == "ivan@example.com"   # email в нижнем регистре
    assert dev["cost_by_contract"] == 2500 and dev["currency"] == "RUB"
    assert dev["period_start"] == date(2026, 8, 1) and dev["period_end"] == date(2026, 12, 31)
    assert dev["project_key"] == "OP-99" and dev["project_name"] == "МаркетПро"
    assert dev["status_group"] == "active"


def test_missing_rate_is_none_not_zero():
    dev = parse_developer(_issue(cost=None, project=None), IDS)
    assert dev["cost_by_contract"] is None and dev["project_key"] is None


def test_status_groups():
    assert status_group("In Progress") == "active" and status_group("ToDo") == "active"
    assert status_group("Done") == "done" and status_group("") == "done"


def test_project_from_links_ignores_other_link_targets():
    links = [{"type": {"name": "Relates"}, "outwardIssue": {"key": "DOC-1", "fields": {"issuetype": {"name": "Contract"}}}}]
    assert project_from_links(links) == (None, None)


def _dev(key, name, email, rate, project=None, group="active", updated=None):
    return {"issue_key": key, "full_name": name, "email": email, "cost_by_contract": rate,
            "project_name": project, "status_group": group, "updated_jira": updated}


def test_match_by_email_then_name_and_never_without_rate():
    devs = [_dev("OP-1", "Иван Петров", "ivan@example.com", 2500), _dev("OP-2", "Анна Ким", None, None)]
    assert match_developer("Другое Имя", "IVAN@example.com", "Альфа Ритейл", devs)["issue_key"] == "OP-1"
    assert match_developer("петров иван", None, "Альфа Ритейл", devs)["issue_key"] == "OP-1"
    assert match_developer("Анна Ким", None, "Альфа Ритейл", devs) is None        # у разработчика нет ставки
    assert match_developer("Борис Новиков", None, "Альфа Ритейл", devs) is None   # не нашли — не выдумываем
    assert match_developer("Иван", None, "Альфа Ритейл", devs) is None            # одно слово — не ФИО


def test_match_tolerates_other_email_domain_and_patronymic():
    devs = [_dev("OP-7", "Морозова Татьяна Павловна", "tatyana.morozova@team.example", 2600)]
    assert match_developer("Кто-то", "tatyana.morozova@agency.example", "ФинБанк", devs)["issue_key"] == "OP-7"   # другой домен
    assert match_developer("Татьяна Морозова", None, "ФинБанк", devs)["issue_key"] == "OP-7"                   # без отчества
    assert match_developer("Татьяна Иванова", None, "ФинБанк", devs) is None                                    # другая фамилия
    assert match_developer("Морозова", None, "ФинБанк", devs) is None                                           # одно слово


def test_match_prefers_project_then_active_then_fresh():
    devs = [
        _dev("OP-1", "Иван Петров", "i@x.ru", 2000, "МаркетПро", "done", datetime(2026, 1, 1)),
        _dev("OP-2", "Иван Петров", "i@x.ru", 2600, "Альфа Ритейл", "done", datetime(2025, 1, 1)),
        _dev("OP-3", "Иван Петров", "i@x.ru", 2800, "Другой", "active", datetime(2026, 5, 1)),
    ]
    assert match_developer("Иван Петров", "i@x.ru", "Альфа Ритейл", devs)["issue_key"] == "OP-2"   # проект вкладки
    assert match_developer("Иван Петров", "i@x.ru", "Неизвестный", devs)["issue_key"] == "OP-3"  # затем активная


# ── синхронизация и API ───────────────────────────────────────────────────

STAFF_FIELDS = {
    "ФИО": "customfield_20001", "Должность": "customfield_20002", "Отдел": "customfield_20003",
    "Формат договорных отношений": "customfield_20004", "Ставка rate/gross": "customfield_20005",
    "Дата расчёта": "customfield_20006", "ФИО Руководителя": "customfield_20007", "Email": "customfield_20008",
}


def _staff_issue(key="STAFF-74", fio="Соколов Олег Евгеньевич", rate="90 000", status="Работает"):
    return {"key": key, "fields": {
        "summary": f"Сотрудник {fio}", "status": {"name": status},
        "customfield_20001": fio, "customfield_20002": "Manual QA Engineer", "customfield_20003": {"value": "Аутсорс"},
        "customfield_20004": {"value": "ИП"}, "customfield_20005": rate, "customfield_20006": "12-15/30",
        "customfield_20007": "Андрей Козлов", "customfield_20008": "Oleg.Sokolov@team.example",
        "created": "2025-01-10T10:00:00.000+0300", "updated": "2026-09-01T10:00:00.000+0300",
    }}


class FakeJira:
    issues: list = []
    staff: list = []

    def __init__(self, *a, **k):
        pass

    async def aclose(self):
        return None

    async def get_custom_field_ids(self):
        return dict(STAFF_FIELDS)

    async def search_issues(self, jql, fields, expand=None, page_size=100):
        return list(self.staff if "Сотрудник" in jql else self.issues)


def _patch(monkeypatch, app_client):
    settings = SimpleNamespace(jira_base_url="https://x.atlassian.net", jira_email="a@b.c", jira_api_token="tok")
    monkeypatch.setattr("app.config.get_settings", lambda: settings)
    monkeypatch.setattr("app.services.jira_client.JiraClient", FakeJira)
    monkeypatch.setattr("app.db.database.AsyncSessionLocal", app_client.session_factory)


def test_sync_loads_developers_and_updates_in_place(app_client, monkeypatch):
    from app.models import JiraDeveloper
    from app.services.jira_developers import sync_developers

    _patch(monkeypatch, app_client)
    FakeJira.issues = [_issue("OP-1", cost=2500), _issue("OP-2", fio="Анна Ким", email=None, cost=None, project=None)]

    first = asyncio.run(sync_developers())
    assert first == {"fetched": 2, "inserted": 2, "updated": 0, "with_rate": 1,
                     "employees_linked": {"checked": 0, "linked": 0, "changed": 0, "unlinked": 0},
                     "staff": {"fetched": 0, "inserted": 0, "updated": 0, "with_rate": 0}}

    FakeJira.issues = [_issue("OP-1", cost=2700), _issue("OP-2", fio="Анна Ким", email=None, cost=None, project=None)]
    second = asyncio.run(sync_developers())
    assert second["inserted"] == 0 and second["updated"] == 2

    async def rows():
        async with app_client.session_factory() as db:
            return {r.issue_key: r for r in (await db.execute(select(JiraDeveloper))).scalars().all()}

    data = asyncio.run(rows())
    assert float(data["OP-1"].cost_by_contract) == 2700 and data["OP-1"].project_name == "МаркетПро"
    assert data["OP-2"].cost_by_contract is None


def test_developers_api_filters_and_permissions(app_client, accountant_headers, admin_headers, sync_engine):
    from sqlalchemy.orm import Session

    from app.models import JiraDeveloper

    with Session(sync_engine) as s:
        s.add_all([
            JiraDeveloper(issue_key="OP-1", status="In Progress", status_group="active", full_name="Иван Петров",
                          email="ivan@example.com", cost_by_contract=2500, project_name="МаркетПро"),
            JiraDeveloper(issue_key="OP-2", status="Done", status_group="done", full_name="Анна Ким",
                          cost_by_contract=None, project_name="Альфа Ритейл"),
        ])
        s.commit()

    body = app_client.get("/api/jira-developers/", headers=accountant_headers).json()
    assert body["total"] == 2 and body["with_rate"] == 1 and body["rate_unit"] == "₽/ч"
    assert {i["issue_key"] for i in app_client.get("/api/jira-developers/?status_group=active", headers=accountant_headers).json()["items"]} == {"OP-1"}
    assert [i["issue_key"] for i in app_client.get("/api/jira-developers/?only_with_rate=true", headers=accountant_headers).json()["items"]] == ["OP-1"]
    assert [i["issue_key"] for i in app_client.get("/api/jira-developers/?q=нц", headers=accountant_headers).json()["items"]] == ["OP-2"]

    assert app_client.post("/api/jira-developers/sync", headers=accountant_headers).status_code == 403
    assert app_client.post("/api/jira-developers/sync", headers=admin_headers).status_code == 503   # токена Jira в тестах нет


def test_project_table_suggests_cost_rate_from_jira(app_client, admin_headers, sync_engine):
    from sqlalchemy.orm import Session

    from app.models import JiraDeveloper
    from test_api_outsource_projects import GID, _sync, _table
    from test_outsource_projects import _grid

    _sync(app_client, _grid())
    with Session(sync_engine) as s:
        s.add(JiraDeveloper(issue_key="OP-5", status="In Progress", status_group="active", full_name="Иван Петров",
                            cost_by_contract=620, project_name="Альфа Ритейл"))
        s.commit()

    table = _table(app_client, admin_headers, GID)
    row = next(r for r in table["rows"] if r["person_name"] == "Иван Петров")
    assert row["jira_rate"] == 620 and row["jira_rate_issue"] == "OP-5"
    assert row["values"]["cost_rate"] == 500                                       # в таблице 500
    assert row["jira_rate_suggestion"]["kind"] == "diff"                           # предлагаем принять 620
    anna = next(r for r in table["rows"] if r["person_name"] == "Анна Смирнова")
    assert anna["jira_rate"] is None and anna["jira_rate_suggestion"] is None      # не нашли — не выдумываем


# ── штат из Jira (#42) ────────────────────────────────────────────────────

def test_parse_rate_guesses_unit_by_size_and_never_invents():
    from app.services.jira_developers import parse_rate

    assert parse_rate("1 500") == (1500.0, "hour")
    assert parse_rate("100 000") == (100000.0, "month")
    assert parse_rate("1,5") == (1.5, "hour")
    assert parse_rate("договорная") == (None, None) and parse_rate(None) == (None, None) and parse_rate("0") == (None, None)


def test_parse_staff_fields():
    from app.services.jira_developers import parse_staff, resolve_staff_field_ids

    ids = resolve_staff_field_ids(STAFF_FIELDS)
    row = parse_staff(_staff_issue(), ids)
    assert row["full_name"] == "Соколов Олег Евгеньевич" and row["email"] == "oleg.sokolov@team.example"
    assert row["department"] == "Аутсорс" and row["contract_format"] == "ИП" and row["position"] == "Manual QA Engineer"
    assert row["rate_amount"] == 90000 and row["rate_unit"] == "month" and row["status_group"] == "working"
    assert parse_staff(_staff_issue(status="Уволен"), ids)["status_group"] == "dismissed"


def test_sync_loads_staff_and_hourly_rate_feeds_project_hint(app_client, monkeypatch, admin_headers, sync_engine):
    from app.models import JiraStaff
    from app.services.jira_developers import load_developers, sync_developers

    _patch(monkeypatch, app_client)
    FakeJira.issues = []
    FakeJira.staff = [_staff_issue("STAFF-74"), _staff_issue("STAFF-75", fio="Анна Ким", rate="1 800")]
    result = asyncio.run(sync_developers())
    assert result["staff"] == {"fetched": 2, "inserted": 2, "updated": 0, "with_rate": 2}

    async def devs():
        async with app_client.session_factory() as db:
            return await load_developers(db)

    loaded = asyncio.run(devs())
    assert [d["full_name"] for d in loaded] == ["Анна Ким"]             # месячную ставку в подсказку не берём
    assert loaded[0]["cost_by_contract"] == 1800

    listing = app_client.get("/api/jira-developers/staff?q=соколов", headers=admin_headers).json()
    assert listing["total"] == 2 and [i["issue_key"] for i in listing["items"]] == ["STAFF-74"]
    assert listing["items"][0]["rate_unit"] == "month" and listing["items"][0]["rate_raw"] == "90 000"
    working = app_client.get("/api/jira-developers/staff?status_group=dismissed", headers=admin_headers).json()
    assert working["items"] == []

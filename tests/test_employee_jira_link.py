"""Автопривязка сотрудников к карточкам Jira и ручная правка (#44)."""

from __future__ import annotations

import asyncio
from datetime import datetime

from sqlalchemy.orm import Session

from app.models import Employee, JiraDeveloper, JiraStaff
from app.services.employee_jira_link import (
    auto_link_employees,
    pick_developer_card,
    pick_developer_cards,
    pick_staff_card,
)
from app.services.jira_developers import resolve_developer
from test_api_employees_payroll import _employee


def _staff(key, name, email=None, group="working", updated=None):
    return {"issue_key": key, "full_name": name, "email": email, "status_group": group, "updated_jira": updated}


def _dev(key, name, email=None, rate=None, group="active", updated=None):
    return {"issue_key": key, "full_name": name, "email": email, "cost_by_contract": rate,
            "status_group": group, "updated_jira": updated}


def test_pick_staff_prefers_working_card_and_matches_by_name_or_email_local_part():
    cards = [_staff("STAFF-1", "Соколов Олег Евгеньевич", group="dismissed"),
             _staff("STAFF-9", "Соколов Олег Евгеньевич", group="working")]
    assert pick_staff_card("Олег Соколов", None, cards) == "STAFF-9"
    assert pick_staff_card("Oleg Sokolov", "oleg.sokolov@agency.example",
                           [_staff("STAFF-5", "Кто-то", "oleg.sokolov@team.example")]) == "STAFF-5"   # другой домен
    assert pick_staff_card("Олег", None, cards) is None                                              # одно слово


def test_match_by_transliterated_and_fuzzy_names():
    from app.services.jira_developers import same_person

    ru = lambda name, email=None: {"full_name": name, "email": email}
    assert same_person("Oleg Sokolov", "oleg.sokolov@team.example", ru("Соколов Олег Евгеньевич"))        # латиница ↔ кириллица
    assert same_person("Aleksey Lebedev", "a.lebedev@agency.example", ru("Лебедев Алексей Юрьевич"))        # Lebedev / Лебедев
    assert same_person("Alex Dubrovsky", "aleksei.dubrovskiy@team.example", ru("Дубровский Алексей"))      # Alex / Алексей через почту
    assert same_person("Anastasia Morozova", "a.orlova@agency.example", ru("Морозова Анастасия Сергеевна"))  # чужая фамилия в почте
    assert not same_person("Ivan Sidorov", None, ru("Иванов Сидоров"))                                    # Ivan ≠ Иванов
    assert not same_person("Gleb Smirnov", None, ru("Смирнов Игорь"))                                     # фамилия совпала, имя нет
    assert not same_person("Aleksandr", None, ru("Александр Карасов"))                                    # одно слово без почты


def test_pick_developer_prefers_card_with_rate_then_active_then_fresh():
    cards = [_dev("OP-1", "Иван Петров", rate=None), _dev("OP-2", "Иван Петров", rate=2000, group="done"),
             _dev("OP-3", "Иван Петров", rate=2500, group="active", updated=datetime(2026, 5, 1))]
    assert pick_developer_card("Иван Петров", None, cards) == "OP-3"


def test_resolve_developer_prefers_linked_card_over_fuzzy_match():
    devs = [_dev("OP-1", "Иван Петров", "i@x.ru", rate=2000), _dev("OP-2", "Другой Человек", None, rate=3300)]
    emp = {"email": "i@x.ru", "jira_developer_keys": ["OP-2"], "jira_staff_key": None}
    assert resolve_developer("Иван Петров", emp, None, devs)["issue_key"] == "OP-2"       # привязка приоритетнее
    assert resolve_developer("Иван Петров", {"email": "i@x.ru"}, None, devs)["issue_key"] == "OP-1"
    unrated = {"jira_developer_keys": ["OP-9"]}
    assert resolve_developer("Иван Петров", unrated, None, devs)["issue_key"] == "OP-1"   # у привязанной нет ставки


def test_auto_link_employees_skips_manual_and_relinks_auto(app_client, sync_engine):
    with Session(sync_engine) as s:
        s.add_all([
            JiraStaff(issue_key="STAFF-74", status="Работает", status_group="working", full_name="Соколов Олег Евгеньевич",
                      email="oleg.sokolov@team.example"),
            JiraDeveloper(issue_key="OP-8", status="In Progress", status_group="active", full_name="Морозова Татьяна Павловна",
                          cost_by_contract=2600, project_name="ФинБанк"),
            Employee(full_name="Oleg Sokolov", email="oleg.sokolov@agency.example", is_active=True),
            Employee(full_name="Татьяна Морозова", email="t.f@agency.example", is_active=True),
            Employee(full_name="Ручной Человек", email="m@agency.example", is_active=True, jira_staff_key="STAFF-74",
                     jira_link_source="manual"),
            Employee(full_name="Никому Неизвестный", email="n@agency.example", is_active=True),
        ])
        s.commit()

    async def run():
        async with app_client.session_factory() as db:
            return await auto_link_employees(db)

    stats = asyncio.run(run())
    assert stats == {"checked": 3, "linked": 2, "changed": 2, "unlinked": 1}       # ручной не проверялся

    with Session(sync_engine) as s:
        rows = {e.full_name: e for e in s.query(Employee).all()}
    assert rows["Oleg Sokolov"].jira_staff_key == "STAFF-74" and rows["Oleg Sokolov"].jira_link_source == "auto"
    assert rows["Татьяна Морозова"].jira_developer_key == "OP-8" and rows["Татьяна Морозова"].jira_developer_keys == ["OP-8"]
    assert rows["Ручной Человек"].jira_link_source == "manual" and rows["Ручной Человек"].jira_staff_key == "STAFF-74"
    assert rows["Никому Неизвестный"].jira_link_source is None


def test_employee_api_shows_cards_and_manual_edit(app_client, admin_headers, accountant_headers, sync_engine):
    with Session(sync_engine) as s:
        s.add_all([
            JiraStaff(issue_key="STAFF-74", status="Работает", status_group="working", full_name="Соколов Олег Евгеньевич",
                      position="Manual QA Engineer", department="Аутсорс", contract_format="СЗ", rate_raw="90 000",
                      rate_unit="month"),
            JiraDeveloper(issue_key="OP-8", status="In Progress", status_group="active", full_name="Иванов Пётр",
                          cost_by_contract=2600, project_name="ФинБанк"),
        ])
        s.commit()
    emp = _employee(app_client, admin_headers, name="Борис Новиков", email="boris.novikov@agency.example")

    auto = app_client.post("/api/employees/auto-link-jira", headers=accountant_headers)
    assert auto.status_code == 200 and auto.json()["linked"] == 0                   # по ФИО/почте не совпадает

    linked = app_client.put(f"/api/employees/{emp['id']}/jira-link",
                            json={"jira_staff_key": "STAFF-74", "jira_developer_keys": ["OP-8"]}, headers=accountant_headers)
    body = linked.json()
    assert linked.status_code == 200 and body["jira_link_source"] == "manual"
    assert body["jira_staff"]["position"] == "Manual QA Engineer" and body["jira_developer"]["cost_by_contract"] == 2600 and body["jira_developer_keys"] == ["OP-8"]
    shown = next(e for e in app_client.get("/api/employees/", headers=admin_headers).json() if e["id"] == emp["id"])
    assert shown["jira_staff"]["department"] == "Аутсорс"

    assert app_client.put(f"/api/employees/{emp['id']}/jira-link", json={"jira_staff_key": "NOPE-1"},
                          headers=admin_headers).status_code == 422
    detached = app_client.put(f"/api/employees/{emp['id']}/jira-link", json={}, headers=admin_headers).json()
    assert detached["jira_staff"] is None and detached["jira_link_source"] == "manual"   # «не привязывать» держится

    reset = app_client.put(f"/api/employees/{emp['id']}/jira-link", json={"auto": True}, headers=admin_headers).json()
    assert reset["jira_link_source"] is None                                             # автоподбор ничего не нашёл


def test_project_table_uses_linked_card_for_rate(app_client, admin_headers, sync_engine):
    from test_api_outsource_projects import GID, _sync, _table
    from test_outsource_projects import _grid

    _sync(app_client, _grid())
    with Session(sync_engine) as s:
        s.add(JiraDeveloper(issue_key="OP-77", status="In Progress", status_group="active", full_name="Совсем Другое Имя",
                            cost_by_contract=3100, project_name="Альфа Ритейл"))
        s.add(Employee(full_name="Иван Петров", email="ivan@example.com", is_active=True,
                       jira_developer_key="OP-77", jira_developer_keys=["OP-77"], jira_link_source="manual"))
        s.commit()

    row = next(r for r in _table(app_client, admin_headers, GID)["rows"] if r["person_name"] == "Иван Петров")
    assert row["jira_rate"] == 3100 and row["jira_rate_issue"] == "OP-77"                  # привязка, а не догадка по ФИО


def test_similar_but_different_surnames_are_not_linked():
    """Aleksandr Tarasov не должен привязываться к «Александр Карасов» (одна буква в начале фамилии)."""
    from app.services.jira_developers import same_person

    card = {"full_name": "Александр Карасов", "email": None}
    assert not same_person("Aleksandr", "aleksandr.tarasov@team.example", card)
    assert not same_person("Aleksandr Tarasov", None, card)
    assert same_person("Aleksandr Karasov", None, card)                    # настоящий однофамилец по написанию — привязывается
    assert same_person("Yelena Smirnova", None, {"full_name": "Смирнова Елена"})   # Yelena / Елена: первая буква не мешает
    assert not same_person("Ivan Sidorov", None, {"full_name": "Иванов Сидоров"})


def test_employee_on_several_projects_keeps_all_cards_and_rate_follows_the_project():
    """У человека несколько карточек Developer (по проекту): ставка берётся с карточки проекта вкладки."""
    from datetime import datetime as dt

    devs = [
        _dev("OP-1", "Иван Петров", "i@x.ru", rate=2000, updated=dt(2026, 1, 1)) | {"project_name": "МаркетПро"},
        _dev("OP-2", "Иван Петров", "i@x.ru", rate=2600, updated=dt(2026, 2, 1)) | {"project_name": "Альфа Ритейл"},
        _dev("OP-3", "Иван Петров", "i@x.ru", rate=None) | {"project_name": "Другой"},
    ]
    assert pick_developer_cards("Иван Петров", "i@x.ru", devs)[:2] == ["OP-2", "OP-1"]            # лучшие первыми, все найдены
    assert len(pick_developer_cards("Иван Петров", "i@x.ru", devs)) == 3
    emp = {"email": "i@x.ru", "jira_developer_keys": ["OP-1", "OP-2", "OP-3"]}
    assert resolve_developer("Иван Петров", emp, "МаркетПро", devs)["issue_key"] == "OP-1"            # проект вкладки «МаркетПро»
    assert resolve_developer("Иван Петров", emp, "Альфа Ритейл", devs)["issue_key"] == "OP-2"
    assert resolve_developer("Иван Петров", emp, "Без проекта", devs)["issue_key"] == "OP-2"       # иначе свежая активная со ставкой


def test_manual_link_accepts_several_developer_cards(app_client, admin_headers, sync_engine):
    with Session(sync_engine) as s:
        s.add_all([
            JiraDeveloper(issue_key="OP-1", status="In Progress", status_group="active", full_name="А", cost_by_contract=2000, project_name="МаркетПро"),
            JiraDeveloper(issue_key="OP-2", status="In Progress", status_group="active", full_name="Б", cost_by_contract=2600, project_name="Альфа Ритейл"),
        ])
        s.commit()
    emp = _employee(app_client, admin_headers, name="Борис Новиков", email="boris@agency.example")
    body = app_client.put(f"/api/employees/{emp['id']}/jira-link", json={"jira_developer_keys": ["OP-1", "OP-2", "OP-1"]},
                          headers=admin_headers).json()
    assert body["jira_developer_keys"] == ["OP-1", "OP-2"]                                       # без дублей, порядок сохранён
    assert [d["project_name"] for d in body["jira_developers"]] == ["МаркетПро", "Альфа Ритейл"]
    assert app_client.put(f"/api/employees/{emp['id']}/jira-link", json={"jira_developer_keys": ["NOPE"]},
                          headers=admin_headers).status_code == 422


def test_employee_exposes_full_jira_card_details(app_client, admin_headers, sync_engine):
    """Карточка сотрудника показывает данные Jira целиком, а не только подпись: должность, договор, ставка, руководитель, ссылки."""
    from datetime import date

    with Session(sync_engine) as s:
        s.add_all([
            JiraStaff(issue_key="STAFF-51", status="Работает", status_group="working", full_name="Волков Виктор Михайлович",
                      position="Backend", department="Аутстаф", contract_format="ИП", rate_raw="2 000", rate_amount=2000,
                      rate_unit="hour", payment_date="12-15/30", manager_name="Андрей Козлов"),
            JiraDeveloper(issue_key="OP-5", status="In Progress", status_group="active", full_name="Волков Виктор",
                          role="Python", cost_by_contract=2500, currency="RUB", project_name="ФинБанк",
                          period_start=date(2026, 8, 1), period_end=date(2026, 12, 31)),
        ])
        s.commit()
    emp = _employee(app_client, admin_headers, name="Виктор Волков", email="v@agency.example")
    body = app_client.put(f"/api/employees/{emp['id']}/jira-link",
                          json={"jira_staff_key": "STAFF-51", "jira_developer_keys": ["OP-5"]}, headers=admin_headers).json()
    staff, dev = body["jira_staff"], body["jira_developers"][0]
    assert staff["contract_format"] == "ИП" and staff["rate_amount"] == 2000 and staff["rate_unit"] == "hour"
    assert staff["payment_date"] == "12-15/30" and staff["manager_name"] == "Андрей Козлов"
    assert staff["url"].endswith("/browse/STAFF-51")
    assert dev["role"] == "Python" and dev["period_start"] == "2026-08-01" and dev["url"].endswith("/browse/OP-5")

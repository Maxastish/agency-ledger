"""Тесты часов из Jira в таблицах проектов: период из метки, подсказки, привязка по ФИО."""

from __future__ import annotations

from datetime import date

from app.services.outsource_jira_hours import (
    hours_for_row,
    jira_suggestion,
    link_by_name,
    link_employee,
    plan_accept_all,
    parse_period_label,
)

TODAY = date(2026, 10, 15)


def test_period_from_day_month_range():
    assert parse_period_label("01.08-31.08", TODAY) == date(2026, 8, 1)
    assert parse_period_label("01.08 - 31.08", TODAY) == date(2026, 8, 1)


def test_period_from_month_name_with_and_without_year():
    assert parse_period_label("Август 2026", TODAY) == date(2026, 8, 1)
    assert parse_period_label("август", TODAY) == date(2026, 8, 1)
    assert parse_period_label("Август 26", TODAY) == date(2026, 8, 1)
    assert parse_period_label("1-10 октября", TODAY) == date(2026, 10, 1)


def test_year_inferred_as_most_recent_past_month():
    # ноябрь ещё не наступил (сегодня октябрь) -> прошлый год
    assert parse_period_label("ноябрь", TODAY) == date(2025, 11, 1)
    assert parse_period_label("01.12-31.12", TODAY) == date(2025, 12, 1)


def test_implausible_explicit_year_is_ignored():
    # опечатка в реальной вкладке: «август 2028»
    label = "01.08-31.08 (расчет. месяц - август 2028)"
    assert parse_period_label(label, TODAY) == date(2026, 8, 1)


def test_unparseable_label_is_none():
    assert parse_period_label("", TODAY) is None
    assert parse_period_label(None, TODAY) is None
    assert parse_period_label("итого", TODAY) is None


def test_hours_for_row_requires_link_and_period():
    hours = {("e1", date(2026, 8, 1)): 120.5}
    assert hours_for_row("e1", date(2026, 8, 1), hours) == 120.5
    assert hours_for_row(None, date(2026, 8, 1), hours) is None      # человек не привязан
    assert hours_for_row("e1", None, hours) is None                   # период не разобран
    assert hours_for_row("e1", date(2026, 9, 1), hours) is None       # записей за месяц нет — не «0»


def test_suggestion_kinds():
    assert jira_suggestion(None, None) is None
    assert jira_suggestion(None, 100.0) == {"kind": "fill", "value": 100.0, "current": None}
    assert jira_suggestion(100.0, 100.0)["kind"] == "same"
    assert jira_suggestion(80.0, 100.0) == {"kind": "diff", "value": 100.0, "current": 80.0}


def test_zero_cell_is_a_value_not_empty():
    # 0 в ячейке бухгалтер ввёл осознанно — не перезаписываем молча, предлагаем
    assert jira_suggestion(0.0, 40.0)["kind"] == "diff"


EMPLOYEES = [
    {"id": "e1", "full_name": "Иван Петров"},
    {"id": "e2", "full_name": "Анна Смирнова"},
    {"id": "e3", "full_name": "Иван Петров"},   # полный тёзка
]


def test_link_by_name_exact_ignores_order_and_case():
    assert link_by_name("смирнова АННА", EMPLOYEES) == "e2"


def test_link_by_name_ambiguous_or_missing_gives_none():
    assert link_by_name("Иван Петров", EMPLOYEES) is None   # два сотрудника с таким именем
    assert link_by_name("Борис Ким", EMPLOYEES) is None
    assert link_by_name("Анна", EMPLOYEES) is None           # одно слово — не ФИО
    assert link_by_name(None, EMPLOYEES) is None


def test_link_employee_fuzzy_translit_patronymic_and_ambiguity():
    emps = [
        {"id": "e1", "full_name": "Oleg Sokolov", "email": "oleg.sokolov@team.example", "is_active": True},
        {"id": "e2", "full_name": "Татьяна Белова", "email": "t.o@agency.example", "is_active": True},
        {"id": "e3", "full_name": "Иван Петров", "email": None, "is_active": True},
        {"id": "e4", "full_name": "Иван Петров", "email": None, "is_active": False},
    ]
    assert link_employee("Соколов Олег Евгеньевич", emps) == "e1"      # кириллица ↔ латиница + отчество
    assert link_employee("Белова Татьяна", emps) == "e2"           # порядок слов
    assert link_employee("Петров Иван Сергеевич", emps) == "e3"         # два тёзки — берём единственного активного
    assert link_employee("Борис Новиков", emps) is None                 # нет такого — не выдумываем
    assert link_employee("Олег", emps) is None                          # одно слово — не ФИО


def test_plan_accept_all_prefers_chosen_source_but_fills_from_the_non_empty_one():
    mine = {"fact_expense_hours": 50.0, "cost_rate": 0, "role": "QA", "client_rate": 900.0, "person_name": "Иван"}
    sheet = {"fact_expense_hours": 57.0, "cost_rate": 500.0, "role": "ПМ", "client_rate": 1000.0, "person_name": None}
    jira = {"fact_expense_hours": 60.0, "cost_rate": 2500.0}

    from_sheet = plan_accept_all(mine, sheet, jira, "sheet")
    assert from_sheet["fact_expense_hours"] == (57.0, "sheet")              # оба есть — верим таблице
    assert from_sheet["cost_rate"] == (500.0, "sheet")
    assert from_sheet["role"] == ("ПМ", "sheet") and from_sheet["client_rate"] == (1000.0, "sheet")
    assert "person_name" not in from_sheet                                  # в таблице пусто — своё не затираем

    from_jira = plan_accept_all(mine, sheet, jira, "jira")
    assert from_jira["fact_expense_hours"] == (60.0, "jira") and from_jira["cost_rate"] == (2500.0, "jira")
    assert "role" not in from_jira and "client_rate" not in from_jira       # Jira тут мнения не имеет, у нас не пусто

    # где у нас пусто — подтягиваем из таблицы, даже если выбрана Jira
    assert plan_accept_all({"role": None}, {"role": "ПМ"}, {}, "jira")["role"] == ("ПМ", "sheet")
    # таблица пуста, Jira есть — берём Jira при любом выборе; нигде нет — ничего
    assert plan_accept_all({"fact_expense_hours": None}, {"fact_expense_hours": None}, {"fact_expense_hours": 8.0}, "sheet") == {
        "fact_expense_hours": (8.0, "jira")
    }
    assert plan_accept_all({"fact_expense_hours": 5.0}, {}, {}, "sheet") == {}
    # совпало — менять нечего
    assert plan_accept_all({"cost_rate": 500.0}, {"cost_rate": 500.0}, {"cost_rate": 500.0}, "jira") == {}

"""Тесты начислений по отделам: отдел знает сотрудников без начислений."""

from __future__ import annotations

from app.services.department_payroll import build_department_groups


def _entry(eid, name, dept, gross, net=None, status="draft"):
    return {"employee_id": eid, "full_name": name, "department": dept, "gross_amount": gross,
            "net_amount": net if net is not None else gross * 0.87, "status": status}


def _emp(eid, name, dept):
    return {"employee_id": eid, "full_name": name, "department": dept}


def test_department_with_employees_but_no_entries_is_listed():
    groups = build_department_groups(
        entries=[],
        employees=[_emp(1, "Анна", "Продажи"), _emp(2, "Борис", "Продажи")],
        rate_employee_ids=set(),
    )
    assert len(groups) == 1
    g = groups[0]
    assert g["department"] == "Продажи"
    assert g["employees_total"] == 2 and g["employees_with_payroll"] == 0
    assert g["gross_amount"] == 0
    assert all(not m["has_payroll"] and not m["has_rate"] for m in g["employees"])


def test_counts_mix_of_employees_with_and_without_entries():
    groups = build_department_groups(
        entries=[_entry(1, "Анна", "Продажи", 100000.0)],
        employees=[_emp(1, "Анна", "Продажи"), _emp(2, "Борис", "Продажи")],
        rate_employee_ids={1, 2},
    )
    g = groups[0]
    assert g["employees_total"] == 2 and g["employees_with_payroll"] == 1
    assert g["gross_amount"] == 100000.0
    # с начислением — первыми; у Бориса ставка есть, а начисления нет
    assert [m["full_name"] for m in g["employees"]] == ["Анна", "Борис"]
    assert g["employees"][1]["has_rate"] is True and g["employees"][1]["has_payroll"] is False


def test_employee_with_entry_is_counted_once():
    groups = build_department_groups(
        entries=[_entry(1, "Анна", "HR", 50000.0)],
        employees=[_emp(1, "Анна", "HR")],
        rate_employee_ids=set(),
    )
    assert groups[0]["employees_total"] == 1


def test_inactive_employee_with_entry_still_counted():
    # деактивированный сотрудник с начислением за месяц не пропадает из суммы и списка
    groups = build_department_groups(
        entries=[_entry(9, "Вера", "Финансы", 70000.0)],
        employees=[],
        rate_employee_ids=set(),
    )
    assert groups[0]["employees_total"] == 1 and groups[0]["gross_amount"] == 70000.0


def test_unassigned_group_hidden_without_entries_but_shown_with_them():
    only_unassigned = build_department_groups(
        entries=[], employees=[_emp(1, "Анна", None), _emp(2, "Борис", None)], rate_employee_ids=set()
    )
    assert only_unassigned == []  # 22 сотрудника без отдела — не список «к показу»

    with_entry = build_department_groups(
        entries=[_entry(1, "Анна", None, 10000.0)],
        employees=[_emp(1, "Анна", None), _emp(2, "Борис", None)],
        rate_employee_ids=set(),
    )
    assert len(with_entry) == 1 and with_entry[0]["department"] is None
    assert with_entry[0]["employees_total"] == 2 and with_entry[0]["employees_with_payroll"] == 1


def test_departments_sorted_with_unassigned_last():
    groups = build_department_groups(
        entries=[_entry(1, "А", None, 1.0), _entry(2, "Б", "Финансы", 1.0), _entry(3, "В", "HR", 1.0)],
        employees=[],
        rate_employee_ids=set(),
    )
    assert [g["department"] for g in groups] == ["HR", "Финансы", None]

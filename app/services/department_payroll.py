"""Начисления по отделам с учётом сотрудников без начислений.

Раньше список отделов строился только из начислений: отдел, где у сотрудников
за месяц нет начислений (нет ставки, не созданы), в P&L выглядел как «0» без
объяснений — нельзя было понять, нули это или сотрудник не засчитался. Теперь
отдел знает всех своих активных сотрудников и показывает, у скольких из них
есть начисление.

Чистая функция — без БД; запросы делает роутер.
"""

from __future__ import annotations

from typing import Iterable


def build_department_groups(
    entries: Iterable[dict],
    employees: Iterable[dict],
    rate_employee_ids: set,
) -> list[dict]:
    """entries — начисления месяца: {employee_id, full_name, department, gross_amount,
    net_amount, status}; employees — активные сотрудники: {employee_id, full_name,
    department}; rate_employee_ids — у кого есть действующая ставка на месяц.

    Группа «без отдела» выводится, только если в ней есть начисления (иначе это просто
    все сотрудники, которым отдел ещё не назначен)."""
    groups: dict[str | None, dict] = {}

    def slot(department: str | None) -> dict:
        return groups.setdefault(department, {"members": {}, "has_entries": False})

    for entry in entries:
        group = slot(entry["department"])
        group["members"][entry["employee_id"]] = {**entry, "has_payroll": True}
        group["has_entries"] = True

    for emp in employees:
        group = slot(emp["department"])
        group["members"].setdefault(
            emp["employee_id"],
            {
                "employee_id": emp["employee_id"],
                "full_name": emp["full_name"],
                "department": emp["department"],
                "gross_amount": 0.0,
                "net_amount": None,
                "status": "",
                "has_payroll": False,
            },
        )

    result: list[dict] = []
    for department, group in groups.items():
        if department is None and not group["has_entries"]:
            continue
        members = sorted(
            group["members"].values(),
            key=lambda m: (not m["has_payroll"], m["full_name"].lower()),
        )
        for m in members:
            m["has_rate"] = m["employee_id"] in rate_employee_ids
        with_payroll = [m for m in members if m["has_payroll"]]
        nets = [m["net_amount"] for m in with_payroll]
        result.append(
            {
                "department": department,
                "gross_amount": round(sum(m["gross_amount"] for m in with_payroll), 2),
                "net_amount": None if any(n is None for n in nets) else round(sum(nets), 2),
                "employees_total": len(members),
                "employees_with_payroll": len(with_payroll),
                "employees": members,
            }
        )
    result.sort(key=lambda d: (d["department"] is None, (d["department"] or "").lower()))
    return result

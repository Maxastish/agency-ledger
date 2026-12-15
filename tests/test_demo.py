"""Демо-режим сайта (#70, #71, #73): включение/выключение, три месяца с разными статусами, защита настоящих данных."""

from __future__ import annotations

from datetime import date

from app.demo_seed import demo_periods
from test_api_employees_payroll import _employee, _period, _tax


def _count(client, headers, period, **params):
    query = "&".join(f"{k}={v}" for k, v in params.items())
    return client.get(f"/api/statements/?period={period.isoformat()}" + (f"&{query}" if query else ""), headers=headers).json()


def test_demo_periods_are_three_months_ending_current():
    assert demo_periods(date(2026, 11, 12)) == [date(2026, 9, 1), date(2026, 10, 1), date(2026, 11, 1)]
    assert demo_periods(date(2026, 2, 3)) == [date(2025, 12, 1), date(2026, 1, 1), date(2026, 2, 1)]


def test_demo_enable_fills_empty_sections_and_disable_cleans(app_client, admin_headers):
    assert app_client.get("/api/demo/", headers=admin_headers).json()["exists"] is False
    oldest, middle, newest = demo_periods()
    on = app_client.post("/api/demo/", headers=admin_headers)
    assert on.status_code == 200 and on.json()["exists"]
    assert on.json()["periods"] == [p.isoformat() for p in (oldest, middle, newest)] and on.json()["period"] == newest.isoformat()

    for period, status in ((oldest, "paid"), (middle, "approved"), (newest, "draft")):
        listed = _count(app_client, admin_headers, period)
        assert len(listed) == 15                                            # 3 вида × (все формы + 4 формы)
        assert {s["status"] for s in listed} == {status}
        assert len(app_client.get(f"/api/payroll-entries/?period={period.isoformat()}", headers=admin_headers).json()) == 6
    paid = _count(app_client, admin_headers, oldest, kind="month")[0]
    assert paid["paid_date"] is not None
    month_all = next(s for s in _count(app_client, admin_headers, newest) if s["kind"] == "month" and s["employment_type"] is None)
    assert month_all["totals"]["count"] == 6 and month_all["totals"]["to_pay"] > 0
    # суммы по месяцам отличаются
    older_all = next(s for s in _count(app_client, admin_headers, oldest) if s["kind"] == "month" and s["employment_type"] is None)
    assert older_all["totals"]["to_pay"] != month_all["totals"]["to_pay"]

    rules = app_client.get("/api/tax-rules/", headers=admin_headers).json()
    assert {r["employment_type"] for r in rules} == {"ip", "self_employed", "labor_contract", "gph"}
    assert all("ДЕМО" in r["description"] for r in rules)
    employees = app_client.get("/api/employees/?include_inactive=true", headers=admin_headers).json()
    ivan = next(e for e in employees if e["full_name"] == "Иванов Иван (демо)")
    absences = app_client.get(f"/api/absences/?employee_id={ivan['id']}", headers=admin_headers).json()
    assert [a["kind"] for a in absences] == ["vacation"] and absences[0]["date_from"].startswith(f"{middle:%Y-%m}")
    # скрытые «ДЕМО» не попадают в обычный список сотрудников
    assert not any(e["full_name"].endswith("(демо)") for e in app_client.get("/api/employees/", headers=admin_headers).json())
    # повторное включение не плодит дубли
    assert app_client.post("/api/demo/", headers=admin_headers).status_code == 200
    assert len(_count(app_client, admin_headers, newest)) == 15
    assert len(app_client.get("/api/tax-rules/", headers=admin_headers).json()) == 4

    off = app_client.delete("/api/demo/", headers=admin_headers).json()
    assert off["removed"] == 6 and off["exists"] is False and off["period"] is None
    for period in (oldest, middle, newest):
        assert _count(app_client, admin_headers, period) == []
        assert app_client.get(f"/api/payroll-entries/?period={period.isoformat()}", headers=admin_headers).json() == []
    assert app_client.get("/api/tax-rules/", headers=admin_headers).json() == []


def test_demo_is_admin_only_but_status_is_visible(app_client, accountant_headers):
    assert app_client.post("/api/demo/", headers=accountant_headers).status_code == 403
    assert app_client.delete("/api/demo/", headers=accountant_headers).status_code == 403
    assert app_client.get("/api/demo/", headers=accountant_headers).status_code == 200


def test_demo_keeps_real_tax_rule_and_real_data(app_client, admin_headers):
    _tax(app_client, admin_headers, "ip", 7)                                # настоящая ставка уже есть
    real = _employee(app_client, admin_headers, name="Настоящий Сотрудник", email="real@x.ru")
    _period(app_client, admin_headers, real["id"], "2025-01-01", amount=100000, employment_type="ip")
    assert app_client.post("/api/demo/", headers=admin_headers).status_code == 200
    rules = {r["employment_type"]: r for r in app_client.get("/api/tax-rules/", headers=admin_headers).json()}
    assert rules["ip"]["tax_rate_pct"] == 7 and "ДЕМО" not in (rules["ip"]["description"] or "")   # настоящая не тронута
    assert app_client.delete("/api/demo/", headers=admin_headers).status_code == 200
    rules = app_client.get("/api/tax-rules/", headers=admin_headers).json()
    assert [r["employment_type"] for r in rules] == ["ip"]                  # убрались только демо-ставки
    assert any(e["full_name"] == "Настоящий Сотрудник" for e in app_client.get("/api/employees/", headers=admin_headers).json())


def _real_entry(client, headers, employee_id, period):
    resp = client.post("/api/payroll-entries/", json={"employee_id": employee_id, "period": period.isoformat()}, headers=headers)
    assert resp.status_code == 201, resp.text
    client.post(f"/api/payroll-entries/{resp.json()['id']}/confirm", headers=headers)


def test_demo_skips_months_with_real_entries_and_refuses_when_all_taken(app_client, admin_headers):
    _tax(app_client, admin_headers, "ip", 6)
    real = _employee(app_client, admin_headers, name="Настоящий Сотрудник", email="real@x.ru")
    _period(app_client, admin_headers, real["id"], "2025-01-01", amount=100000, employment_type="ip")
    oldest, middle, newest = demo_periods()
    _real_entry(app_client, admin_headers, real["id"], newest)
    assert app_client.post("/api/statements/", json={"period": newest.isoformat(), "kind": "month"}, headers=admin_headers).status_code == 201

    on = app_client.post("/api/demo/", headers=admin_headers)                # свободны два старших месяца
    assert on.status_code == 200 and on.json()["periods"] == [oldest.isoformat(), middle.isoformat()]
    assert len(_count(app_client, admin_headers, newest)) == 1              # настоящая ведомость текущего месяца — одна
    assert app_client.delete("/api/demo/", headers=admin_headers).json()["removed"] == 6
    assert len(_count(app_client, admin_headers, newest)) == 1              # и после выключения на месте

    _real_entry(app_client, admin_headers, real["id"], oldest)
    _real_entry(app_client, admin_headers, real["id"], middle)
    refused = app_client.post("/api/demo/", headers=admin_headers)
    assert refused.status_code == 409 and "настоящие начисления" in refused.json()["detail"]

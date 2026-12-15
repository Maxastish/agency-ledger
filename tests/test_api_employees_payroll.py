"""API: сотрудники, версионность ставок (SCD-2), начисления gross/net, отделы."""

from __future__ import annotations

from datetime import date


def _employee(client, headers, name="Иван Петров", email=None, department=None):
    body = {"full_name": name, "email": email, "department": department}
    resp = client.post("/api/employees/", json=body, headers=headers)
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


def _period(client, headers, employee_id, effective_from, rate_type="monthly", amount=100000,
            employment_type="ip", effective_to=None):
    body = {
        "employee_id": employee_id,
        "effective_from": effective_from,
        "effective_to": effective_to,
        "employment_type": employment_type,
        "rate_type": rate_type,
        "rate_amount": amount,
        "rate_currency": "RUB",
    }
    resp = client.post("/api/employment-periods/", json=body, headers=headers)
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


def _tax(client, admin_headers, employment_type="ip", pct=6):
    resp = client.post(
        "/api/tax-rules/", json={"employment_type": employment_type, "tax_rate_pct": pct}, headers=admin_headers
    )
    assert resp.status_code in (200, 201), resp.text


# ── сотрудники ────────────────────────────────────────────────────────────

def test_employee_crud_department_set_and_clear(app_client, admin_headers):
    emp = _employee(app_client, admin_headers, email="ivan@example.com", department=" Продажи ")
    assert emp["department"] == "Продажи"  # пробелы обрезаются

    patched = app_client.patch(f"/api/employees/{emp['id']}", json={"department": "Финансы"}, headers=admin_headers)
    assert patched.json()["department"] == "Финансы"

    cleared = app_client.patch(f"/api/employees/{emp['id']}", json={"department": None}, headers=admin_headers)
    assert cleared.json()["department"] is None  # явный null снимает отдел

    untouched = app_client.patch(f"/api/employees/{emp['id']}", json={"full_name": "Иван П."}, headers=admin_headers)
    assert untouched.json()["full_name"] == "Иван П."


def test_duplicate_email_is_conflict(app_client, admin_headers):
    _employee(app_client, admin_headers, email="dup@example.com")
    resp = app_client.post(
        "/api/employees/", json={"full_name": "Другой", "email": "dup@example.com"}, headers=admin_headers
    )
    assert resp.status_code == 409


def test_deactivate_hides_from_default_list(app_client, admin_headers):
    emp = _employee(app_client, admin_headers, name="Уходящий")
    assert app_client.delete(f"/api/employees/{emp['id']}", headers=admin_headers).status_code == 200
    ids = [e["id"] for e in app_client.get("/api/employees/", headers=admin_headers).json()]
    assert emp["id"] not in ids
    with_inactive = app_client.get("/api/employees/?include_inactive=true", headers=admin_headers).json()
    assert emp["id"] in [e["id"] for e in with_inactive]


# ── версионность ставок ──────────────────────────────────────────────────

def test_new_period_auto_closes_previous_open_one(app_client, admin_headers):
    emp = _employee(app_client, admin_headers)
    first = _period(app_client, admin_headers, emp["id"], "2026-01-01", amount=100000)
    assert first["effective_to"] is None

    _period(app_client, admin_headers, emp["id"], "2026-07-01", amount=120000)
    periods = app_client.get(f"/api/employment-periods/{emp['id']}", headers=admin_headers).json()
    closed = next(p for p in periods if p["effective_from"] == "2026-01-01")
    assert closed["effective_to"] == "2026-06-30"  # закрыта днём перед новой версией


def test_overlapping_closed_period_is_rejected(app_client, admin_headers):
    emp = _employee(app_client, admin_headers)
    _period(app_client, admin_headers, emp["id"], "2026-01-01", effective_to="2026-06-30")
    resp = app_client.post(
        "/api/employment-periods/",
        json={"employee_id": emp["id"], "effective_from": "2026-03-01", "employment_type": "ip",
              "rate_type": "monthly", "rate_amount": 1, "rate_currency": "RUB"},
        headers=admin_headers,
    )
    assert resp.status_code in (400, 409, 422)


# ── начисления ───────────────────────────────────────────────────────────

def test_payroll_gross_net_from_monthly_rate_and_tax_rule(app_client, admin_headers):
    _tax(app_client, admin_headers, "ip", 6)
    emp = _employee(app_client, admin_headers)
    _period(app_client, admin_headers, emp["id"], "2026-01-01", amount=100000)

    resp = app_client.post(
        "/api/payroll-entries/",
        json={"employee_id": emp["id"], "period": "2026-08-15", "bonus_amount": 10000, "penalty_amount": 2000},
        headers=admin_headers,
    )
    assert resp.status_code == 201, resp.text
    entry = resp.json()
    assert entry["period"] == "2026-08-01"             # период нормализуется на 1-е число
    assert float(entry["base_amount"]) == 100000
    assert float(entry["gross_amount"]) == 108000      # база + премия − депремирование
    assert float(entry["net_amount"]) == 101520        # минус 6%


def test_payroll_hourly_rate_uses_hours(app_client, admin_headers):
    _tax(app_client, admin_headers, "ip", 0)
    emp = _employee(app_client, admin_headers)
    _period(app_client, admin_headers, emp["id"], "2026-01-01", rate_type="hourly", amount=1500)
    entry = app_client.post(
        "/api/payroll-entries/",
        json={"employee_id": emp["id"], "period": "2026-08-01", "hours_worked": 100},
        headers=admin_headers,
    ).json()
    assert float(entry["base_amount"]) == 150000


def test_duplicate_payroll_for_period_is_conflict(app_client, admin_headers):
    emp = _employee(app_client, admin_headers)
    _period(app_client, admin_headers, emp["id"], "2026-01-01")
    payload = {"employee_id": emp["id"], "period": "2026-08-01"}
    assert app_client.post("/api/payroll-entries/", json=payload, headers=admin_headers).status_code == 201
    assert app_client.post("/api/payroll-entries/", json=payload, headers=admin_headers).status_code == 409


def test_confirmed_entry_cannot_be_edited_or_deleted(app_client, admin_headers):
    _tax(app_client, admin_headers, "ip", 6)
    emp = _employee(app_client, admin_headers)
    _period(app_client, admin_headers, emp["id"], "2026-01-01")
    entry = app_client.post(
        "/api/payroll-entries/", json={"employee_id": emp["id"], "period": "2026-08-01"}, headers=admin_headers
    ).json()

    confirmed = app_client.post(f"/api/payroll-entries/{entry['id']}/confirm", headers=admin_headers)
    assert confirmed.status_code == 200 and confirmed.json()["status"] == "confirmed"

    assert app_client.patch(
        f"/api/payroll-entries/{entry['id']}", json={"bonus_amount": 1}, headers=admin_headers
    ).status_code == 409
    assert app_client.delete(f"/api/payroll-entries/{entry['id']}", headers=admin_headers).status_code == 409

    app_client.post(f"/api/payroll-entries/{entry['id']}/unconfirm", headers=admin_headers)
    assert app_client.delete(f"/api/payroll-entries/{entry['id']}", headers=admin_headers).status_code == 204


def test_confirm_requires_calculated_net(app_client, admin_headers):
    # налоговой ставки для формы занятости нет -> net не рассчитан -> подтвердить нельзя
    emp = _employee(app_client, admin_headers)
    _period(app_client, admin_headers, emp["id"], "2026-01-01", employment_type="gph")
    entry = app_client.post(
        "/api/payroll-entries/", json={"employee_id": emp["id"], "period": "2026-08-01"}, headers=admin_headers
    ).json()
    assert entry["net_amount"] is None
    assert app_client.post(f"/api/payroll-entries/{entry['id']}/confirm", headers=admin_headers).status_code in (400, 409, 422)


# ── начисления по отделам (P&L) ───────────────────────────────────────────

def test_by_department_counts_employees_without_entries(app_client, admin_headers):
    _tax(app_client, admin_headers, "ip", 6)
    with_entry = _employee(app_client, admin_headers, name="Анна Смирнова", department="Продажи")
    _period(app_client, admin_headers, with_entry["id"], "2026-01-01", amount=50000)
    _employee(app_client, admin_headers, name="Борис Ким", department="Продажи")  # ставки и начисления нет
    app_client.post(
        "/api/payroll-entries/", json={"employee_id": with_entry["id"], "period": "2026-08-01"}, headers=admin_headers
    )

    groups = app_client.get("/api/payroll-entries/by-department?period=2026-08-01", headers=admin_headers).json()
    sales = next(g for g in groups if g["department"] == "Продажи")
    assert sales["employees_total"] == 2 and sales["employees_with_payroll"] == 1
    assert float(sales["gross_amount"]) == 50000
    without = next(e for e in sales["employees"] if e["full_name"] == "Борис Ким")
    assert without["has_payroll"] is False and without["has_rate"] is False


def test_department_without_payroll_still_listed(app_client, admin_headers):
    _employee(app_client, admin_headers, name="Вера Тихая", department="HR")
    groups = app_client.get("/api/payroll-entries/by-department?period=2026-08-01", headers=admin_headers).json()
    hr = next(g for g in groups if g["department"] == "HR")
    assert hr["employees_total"] == 1 and hr["employees_with_payroll"] == 0 and float(hr["gross_amount"]) == 0


# ── свод часов из Jira в начисления ───────────────────────────────────────

def test_hours_sync_creates_and_updates_draft_but_skips_confirmed(app_client, admin_headers):
    import asyncio

    from sqlalchemy import select

    from app.models import JiraWorklogSync, PayrollEntry
    from app.services.payroll_sync import sync_hours_to_payroll

    _tax(app_client, admin_headers, "ip", 0)
    emp = _employee(app_client, admin_headers)
    _period(app_client, admin_headers, emp["id"], "2026-01-01", rate_type="hourly", amount=1000)
    period = date(2026, 8, 1)

    async def run(hours: float):
        async with app_client.session_factory() as db:
            from uuid import UUID

            eid = UUID(emp["id"])
            existing = (await db.execute(select(JiraWorklogSync).where(JiraWorklogSync.employee_id == eid))).scalars().all()
            for row in existing:
                await db.delete(row)
            db.add(JiraWorklogSync(employee_id=eid, jira_issue_key="ALFA-1", jira_project_key="ALFA", period=period, hours=hours))
            await db.commit()
            result = await sync_hours_to_payroll(db, {eid}, {period})
            await db.commit()
            entry = (await db.execute(select(PayrollEntry).where(PayrollEntry.employee_id == eid))).scalar_one()
            return result, entry

    result, entry = asyncio.run(run(10))
    assert result["created"] == 1 and float(entry.base_amount) == 10000

    result, entry = asyncio.run(run(12))
    assert result["updated"] == 1 and float(entry.base_amount) == 12000   # пересчёт, не накопление

    app_client.post(f"/api/payroll-entries/{entry.id}/confirm", headers=admin_headers)
    result, entry = asyncio.run(run(20))
    assert result["skipped"] == 1 and float(entry.base_amount) == 12000   # подтверждённое не трогаем

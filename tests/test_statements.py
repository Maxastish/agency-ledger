"""Ведомости на выплату (#65): суммы по видам, формы занятости, статусы и права, заморозка, выгрузки."""

from __future__ import annotations

import io

from openpyxl import load_workbook

from app.services.statements import to_pay
from test_api_employees_payroll import _employee, _period, _tax


def _entry(client, headers, emp_id, **extra):
    body = {"employee_id": emp_id, "period": "2026-08-01", **extra}
    resp = client.post("/api/payroll-entries/", json=body, headers=headers)
    assert resp.status_code == 201, resp.text
    entry = resp.json()
    assert client.post(f"/api/payroll-entries/{entry['id']}/confirm", headers=headers).status_code == 200
    return entry


def _seed(app_client, headers):
    """Иван (ИП, 100 000, аванс 30 000, премия 10 000), Анна (самозанятая, 80 000, без аванса), Борис — черновик."""
    _tax(app_client, headers, "ip", 6)
    _tax(app_client, headers, "self_employed", 0)
    ivan = _employee(app_client, headers, name="Иван Петров", email="i@x.ru")
    anna = _employee(app_client, headers, name="Анна Ким")
    boris = _employee(app_client, headers, name="Борис Новиков")
    _period(app_client, headers, ivan["id"], "2026-01-01", amount=100000, employment_type="ip")
    _period(app_client, headers, anna["id"], "2026-01-01", amount=80000, employment_type="self_employed")
    _period(app_client, headers, boris["id"], "2026-01-01", amount=50000, employment_type="ip")
    _entry(app_client, headers, ivan["id"], advance_amount=30000, bonus_amount=10000)
    _entry(app_client, headers, anna["id"])
    app_client.post("/api/payroll-entries/", json={"employee_id": boris["id"], "period": "2026-08-01"}, headers=headers)  # draft
    return ivan, anna, boris


def _create(app_client, headers, **body):
    return app_client.post("/api/statements/", json={"period": "2026-08-20", "kind": "month", **body}, headers=headers)


def test_amounts_by_kind():
    assert to_pay("month", 101520, 30000) == 101520
    assert to_pay("advance", 101520, 30000) == 30000
    assert to_pay("salary", 101520, 30000) == 71520
    assert to_pay("salary", 80000, 0) == 80000


def test_month_statement_takes_only_confirmed_entries_and_snapshots_amounts(app_client, admin_headers):
    _seed(app_client, admin_headers)
    resp = _create(app_client, admin_headers)
    assert resp.status_code == 201, resp.text
    st = resp.json()
    assert st["period"] == "2026-08-01" and st["status"] == "draft" and st["form_label"] == "Все формы"
    assert st["totals"]["count"] == 2 and st["totals"]["to_pay"] == 103400 + 80000          # Борис (черновик) не вошёл

    detail = app_client.get(f"/api/statements/{st['id']}", headers=admin_headers).json()
    assert [l["full_name"] for l in detail["lines"]] == ["Анна Ким", "Иван Петров"]
    assert detail["unconfirmed_entries"] == 1                                              # предупреждение: одно не подтверждено
    assert next(l for l in detail["lines"] if l["full_name"] == "Иван Петров")["to_pay"] == 103400


def test_advance_and_salary_statements(app_client, admin_headers):
    _seed(app_client, admin_headers)
    advance = _create(app_client, admin_headers, kind="advance").json()
    assert advance["totals"]["count"] == 1 and advance["totals"]["to_pay"] == 30000         # только у Ивана есть аванс
    salary = _create(app_client, admin_headers, kind="salary").json()
    assert salary["totals"]["to_pay"] == (103400 - 30000) + 80000                           # остаток Ивана + Анна целиком


def test_filter_by_employment_form_and_duplicates(app_client, admin_headers):
    _seed(app_client, admin_headers)
    ip = _create(app_client, admin_headers, employment_type="ip").json()
    assert ip["form_label"] == "ИП" and ip["totals"]["count"] == 1
    assert _create(app_client, admin_headers, employment_type="ip").status_code == 409     # такая уже есть
    assert _create(app_client, admin_headers, employment_type="gph").status_code == 422    # нет строк — не создаём пустую


def test_generate_all_creates_every_useful_kind_once(app_client, admin_headers):
    _seed(app_client, admin_headers)
    first = app_client.post("/api/statements/generate-all", json={"period": "2026-08-01"}, headers=admin_headers).json()
    # месяц и остаток: все формы + ИП + самозанятые = 3 × 2; аванс: все формы + ИП = 2
    assert first["created"] == 8
    again = app_client.post("/api/statements/generate-all", json={"period": "2026-08-01"}, headers=admin_headers).json()
    assert again["created"] == 0
    assert len(app_client.get("/api/statements/?period=2026-08-01", headers=admin_headers).json()) == 8


def test_lifecycle_roles_and_freezing(app_client, admin_headers, accountant_headers):
    ivan, _, _ = _seed(app_client, admin_headers)
    st = _create(app_client, accountant_headers).json()                                    # бухгалтер формирует
    sid = st["id"]

    assert app_client.post(f"/api/statements/{sid}/approve", headers=accountant_headers).status_code == 403   # утверждает директор
    assert app_client.post(f"/api/statements/{sid}/pay", headers=admin_headers).status_code == 409           # неутверждённую не оплатить
    approved = app_client.post(f"/api/statements/{sid}/approve", headers=admin_headers).json()
    assert approved["status"] == "approved" and approved["approved_by"]

    # суммы заморожены: начисление сменили — ведомость прежняя, обновить нельзя, удалить нельзя
    app_client.post(f"/api/payroll-entries/{next(e['id'] for e in app_client.get('/api/payroll-entries/?period=2026-08-01', headers=admin_headers).json() if e['employee_id'] == ivan['id'])}/unconfirm", headers=admin_headers)
    assert app_client.post(f"/api/statements/{sid}/refresh", headers=admin_headers).status_code == 409
    assert app_client.delete(f"/api/statements/{sid}", headers=admin_headers).status_code == 409
    assert app_client.get(f"/api/statements/{sid}", headers=admin_headers).json()["totals"]["to_pay"] == 183400

    paid = app_client.post(f"/api/statements/{sid}/pay", json={"paid_date": "2026-09-05"}, headers=accountant_headers).json()
    assert paid["status"] == "paid" and paid["paid_date"] == "2026-09-05"
    assert app_client.post(f"/api/statements/{sid}/reopen", headers=admin_headers).status_code == 409        # оплаченную в черновик нельзя
    assert app_client.post(f"/api/statements/{sid}/unpay", headers=accountant_headers).status_code == 403
    assert app_client.post(f"/api/statements/{sid}/unpay", headers=admin_headers).json()["status"] == "approved"
    assert app_client.post(f"/api/statements/{sid}/reopen", headers=admin_headers).json()["status"] == "draft"


def test_draft_refresh_picks_up_changes_and_can_be_deleted(app_client, admin_headers):
    ivan, anna, boris = _seed(app_client, admin_headers)
    sid = _create(app_client, admin_headers).json()["id"]
    entries = app_client.get("/api/payroll-entries/?period=2026-08-01", headers=admin_headers).json()
    boris_entry = next(e for e in entries if e["employee_id"] == boris["id"])
    assert app_client.post(f"/api/payroll-entries/{boris_entry['id']}/confirm", headers=admin_headers).status_code == 200

    result = app_client.post(f"/api/statements/{sid}/refresh", headers=admin_headers).json()
    assert result["lines"] == 3 and result["unconfirmed_entries"] == 0
    assert app_client.get(f"/api/statements/{sid}", headers=admin_headers).json()["totals"]["count"] == 3
    assert app_client.delete(f"/api/statements/{sid}", headers=admin_headers).status_code == 204
    assert app_client.get(f"/api/statements/{sid}", headers=admin_headers).status_code == 404


def test_exports_csv_xlsx_pdf(app_client, admin_headers):
    _seed(app_client, admin_headers)
    sid = _create(app_client, admin_headers).json()["id"]

    csv_resp = app_client.get(f"/api/statements/{sid}/export?format=csv", headers=admin_headers)
    assert csv_resp.status_code == 200 and csv_resp.content.startswith("﻿".encode("utf-8"))
    text = csv_resp.content.decode("utf-8-sig")
    assert "Иван П." in text and "Итого" in text and "183400" in text.replace(".0", "")          # реестр: ФИО как «Фамилия И.»

    xlsx = app_client.get(f"/api/statements/{sid}/export?format=xlsx", headers=admin_headers)
    assert xlsx.status_code == 200 and "spreadsheetml" in xlsx.headers["content-type"]
    wb = load_workbook(io.BytesIO(xlsx.content))
    assert wb.sheetnames == ["Реестр", "Расчёт"] and wb["Реестр"]["A1"].value == "AgencyLedger"
    calc = [[c.value for c in r] for r in wb["Расчёт"].iter_rows()]
    assert any(r[1] == "Иван Петров" for r in calc) and calc[-1][1] == "Итого" and calc[-1][-1] == 183400

    pdf = app_client.get(f"/api/statements/{sid}/export?format=pdf", headers=admin_headers)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF") and len(pdf.content) > 2000
    assert "vedomost_2026-08_month_all" in pdf.headers["content-disposition"]
    assert app_client.get(f"/api/statements/{sid}/export?format=docx", headers=admin_headers).status_code == 422


def test_comment_and_listing_filters(app_client, admin_headers):
    _seed(app_client, admin_headers)
    sid = _create(app_client, admin_headers).json()["id"]
    assert app_client.patch(f"/api/statements/{sid}", json={"comment": "  за август  "}, headers=admin_headers).json()["comment"] == "за август"
    assert app_client.get("/api/statements/?status=paid", headers=admin_headers).json() == []
    assert len(app_client.get("/api/statements/?period=2026-08-31&status=draft", headers=admin_headers).json()) == 1


# ── ведомость часов ───────────────────────────────────────────────────────

def _seed_hours(sync_engine):
    from datetime import date

    from sqlalchemy.orm import Session

    from app.models import Employee, JiraWorklogSync

    with Session(sync_engine) as s:
        ivan = Employee(full_name="Иван Петров", email="i@x.ru", is_active=True)
        anna = Employee(full_name="Анна Ким", email="a@x.ru", is_active=True)
        s.add_all([ivan, anna])
        s.flush()
        for emp, key, issue, hours in (
            (ivan, "ALFA", "ALFA-1", 100.5), (ivan, "ALFA", "ALFA-2", 20.0), (ivan, "MEDP", "MEDP-1", 10.25),
            (anna, "ALFA", "ALFA-3", 40.0),
        ):
            s.add(JiraWorklogSync(employee_id=emp.id, jira_issue_key=issue, jira_project_key=key, period=date(2026, 8, 1), hours=hours))
        s.add(JiraWorklogSync(employee_id=anna.id, jira_issue_key="MEDP-9", jira_project_key="MEDP", period=date(2026, 9, 1), hours=99))
        s.commit()


def test_hours_statement_matrix_totals_and_exports(app_client, admin_headers, sync_engine):
    _seed_hours(sync_engine)
    data = app_client.get("/api/statements/hours?period=2026-08-15", headers=admin_headers).json()
    assert data["period"] == "2026-08-01" and data["total_hours"] == 100.5 + 20 + 10.25 + 40      # сентябрь не вошёл
    assert [p["key"] for p in data["projects"]] == ["ALFA", "MEDP"]                              # по убыванию часов
    ivan = next(r for r in data["rows"] if r["full_name"] == "Иван Петров")
    assert ivan["projects"] == {"ALFA": 120.5, "MEDP": 10.25} and ivan["total_hours"] == 130.75

    csv_text = app_client.get("/api/statements/hours/export?period=2026-08-01&format=csv", headers=admin_headers).content.decode("utf-8-sig")
    assert "Ведомость часов" in csv_text and "Иван Петров" in csv_text and "120:30" in csv_text and "Итого" in csv_text   # часы как в Jira

    xlsx = app_client.get("/api/statements/hours/export?period=2026-08-01&format=xlsx", headers=admin_headers)
    ws = load_workbook(io.BytesIO(xlsx.content)).active
    assert [c.value for c in ws[3]][:3] == ["№", "ФИО", "ALFA"] and ws[ws.max_row][1].value == "Итого"

    pdf = app_client.get("/api/statements/hours/export?period=2026-08-01&format=pdf", headers=admin_headers)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert "vedomost_chasov_2026-08" in pdf.headers["content-disposition"]
    empty = app_client.get("/api/statements/hours?period=2026-01-01", headers=admin_headers).json()
    assert empty["rows"] == [] and empty["total_hours"] == 0


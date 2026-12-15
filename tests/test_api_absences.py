"""Отсутствия сотрудников (#25): ручной учёт отпусков/отгулов/больничных."""

from __future__ import annotations

from test_api_employees_payroll import _employee


def _create(app_client, headers, emp_id, **over):
    body = {"employee_id": emp_id, "kind": "vacation", "date_from": "2026-10-05", "date_to": "2026-10-09", **over}
    return app_client.post("/api/absences/", json=body, headers=headers)


def test_create_list_and_days(app_client, admin_headers):
    emp = _employee(app_client, admin_headers)
    created = _create(app_client, admin_headers, emp["id"], comment="Отпуск")
    assert created.status_code == 201 and created.json()["days"] == 5
    listing = app_client.get(f"/api/absences/?employee_id={emp['id']}", headers=admin_headers).json()
    assert [a["kind"] for a in listing] == ["vacation"]


def test_validation_and_unknown_employee(app_client, admin_headers):
    emp = _employee(app_client, admin_headers)
    assert _create(app_client, admin_headers, emp["id"], date_to="2026-10-01").status_code == 422
    assert _create(app_client, admin_headers, emp["id"], kind="strike").status_code == 422
    assert _create(app_client, admin_headers, "00000000-0000-0000-0000-000000000000").status_code == 404


def test_period_filter_includes_overlapping_month(app_client, admin_headers):
    emp = _employee(app_client, admin_headers)
    _create(app_client, admin_headers, emp["id"], date_from="2026-09-28", date_to="2026-10-02")   # хвост в октябре
    _create(app_client, admin_headers, emp["id"], date_from="2026-11-10", date_to="2026-11-12")
    october = app_client.get("/api/absences/?period=2026-10-15", headers=admin_headers).json()
    assert len(october) == 1 and october[0]["date_from"] == "2026-09-28"


def test_patch_and_delete_by_accountant(app_client, admin_headers, accountant_headers):
    emp = _employee(app_client, admin_headers)
    absence = _create(app_client, accountant_headers, emp["id"]).json()
    patched = app_client.patch(f"/api/absences/{absence['id']}", json={"kind": "sick", "date_to": "2026-10-06"},
                               headers=accountant_headers)
    assert patched.status_code == 200 and patched.json()["kind"] == "sick" and patched.json()["days"] == 2
    bad = app_client.patch(f"/api/absences/{absence['id']}", json={"date_to": "2026-10-01"}, headers=accountant_headers)
    assert bad.status_code == 400
    assert app_client.delete(f"/api/absences/{absence['id']}", headers=accountant_headers).status_code == 204
    assert app_client.get("/api/absences/", headers=admin_headers).json() == []

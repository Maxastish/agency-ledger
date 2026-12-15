"""Табель сотрудника в Excel: проекты Jira × дни месяца (#67)."""

import io
import uuid
from datetime import date, timedelta

from openpyxl import load_workbook
from sqlalchemy.orm import Session

from app.models import Employee, JiraWorklogDaily


def _seed(sync_engine):
    with Session(sync_engine) as s:
        ivan = Employee(full_name="Иван Петров", email="ivan.petrov@x.ru", is_active=True)
        anna = Employee(full_name="Анна Ким", email="a@x.ru", is_active=True)
        s.add_all([ivan, anna])
        s.flush()
        for emp, key, issue, day, hours in (
            (ivan, "ALFA", "ALFA-1", date(2026, 10, 1), 4.5),
            (ivan, "ALFA", "ALFA-2", date(2026, 10, 1), 2.0),      # две задачи одного проекта в один день складываются
            (ivan, "ALFA", "ALFA-1", date(2026, 10, 5), 8.0),
            (ivan, "MEDP", "MEDP-7", date(2026, 10, 5), 0.5),
            (ivan, "MEDP", "MEDP-7", date(2026, 9, 30), 99.0),     # другой месяц не входит
            (anna, "ALFA", "ALFA-3", date(2026, 10, 1), 40.0),     # другой сотрудник не входит
        ):
            s.add(JiraWorklogDaily(employee_id=emp.id, jira_issue_key=issue, jira_project_key=key, work_date=day, hours=hours))
        s.commit()
        return str(ivan.id), str(anna.id)


def test_employee_timesheet_xlsx_projects_by_days(app_client, admin_headers, sync_engine):
    ivan, _ = _seed(sync_engine)
    res = app_client.get(f"/api/statements/hours/employee/export?employee_id={ivan}&period=2026-10-17", headers=admin_headers)
    assert res.status_code == 200
    assert "spreadsheetml" in res.headers["content-type"]
    assert "chasy_2026-10_ivan.petrov.xlsx" in res.headers["content-disposition"]

    ws = load_workbook(io.BytesIO(res.content)).active
    assert "Иван Петров" in ws["A1"].value and "октябрь 2026" in ws["A1"].value
    header = [c.value for c in ws[3]]
    assert header[:4] == ["Проект", "Название", 1, 2] and header[2 + 31] == "Всего"      # 31 день октября
    assert [c.value for c in ws[4]][2:4] == ["чт", "пт"]                                  # 1 октября 2026 — четверг

    rows = {ws.cell(row=r, column=1).value: r for r in range(5, ws.max_row + 1)}
    assert list(rows) == ["ALFA", "MEDP", "Итого"]                                        # по убыванию часов
    alfa, medp, foot = rows["ALFA"], rows["MEDP"], rows["Итого"]
    assert ws.cell(row=alfa, column=3).value == timedelta(hours=6.5)                         # 1-е число
    assert ws.cell(row=alfa, column=7).value == timedelta(hours=8)                                 # 5-е число
    assert ws.cell(row=alfa, column=4).value is None                                      # пустой день не заполняется
    assert ws.cell(row=alfa, column=3).number_format == "[h]:mm"
    assert ws.cell(row=medp, column=7).value == timedelta(hours=0.5)
    # итоги — формулы, в «Всего» суммируются дни
    assert ws.cell(row=alfa, column=34).value == f"=SUM(C{alfa}:AG{alfa})"
    assert ws.cell(row=foot, column=7).value == f"=SUM(G{alfa}:G{medp})"


def test_hours_log_lists_date_task_hours_with_summaries(app_client, admin_headers, sync_engine):
    from app.models import JiraWorklogSync

    ivan, anna = _seed(sync_engine)
    with Session(sync_engine) as s:
        s.add(JiraWorklogSync(employee_id=uuid.UUID(ivan), jira_issue_key="ALFA-1", jira_project_key="ALFA",
                              period=date(2026, 10, 1), hours=12.5, issue_summary="Починить выгрузку"))
        s.commit()
    res = app_client.get(f"/api/jira-sync/hours-log?employee_id={ivan}&period=2026-10-20", headers=admin_headers)
    assert res.status_code == 200
    assert [(e["work_date"], e["issue_key"], e["hours"]) for e in res.json()] == [
        ("2026-10-01", "ALFA-1", 4.5), ("2026-10-01", "ALFA-2", 2.0),
        ("2026-10-05", "ALFA-1", 8.0), ("2026-10-05", "MEDP-7", 0.5),          # по дате, затем по ключу; сентябрь и Анна не входят
    ]
    assert res.json()[0]["issue_summary"] == "Починить выгрузку" and res.json()[1]["issue_summary"] is None
    assert app_client.get(f"/api/jira-sync/hours-log?employee_id={anna}&period=2026-01-01", headers=admin_headers).json() == []

    # тот же список — вторым листом Excel
    xlsx = app_client.get(f"/api/statements/hours/employee/export?employee_id={ivan}&period=2026-10-01", headers=admin_headers)
    wb = load_workbook(io.BytesIO(xlsx.content))
    ws = wb["По задачам"]
    assert [c.value for c in ws[3]] == ["Дата", "Задача", "Название", "Проект", "Часы"]
    assert ws["B4"].value == "ALFA-1" and ws["C4"].value == "Починить выгрузку" and ws["E4"].value == timedelta(hours=4.5)
    assert ws.cell(row=ws.max_row, column=1).value == "Итого" and ws.cell(row=ws.max_row, column=5).value == "=SUM(E4:E7)"


def test_hours_log_export_is_single_sheet_with_the_list(app_client, admin_headers, sync_engine):
    ivan, anna = _seed(sync_engine)
    res = app_client.get(f"/api/jira-sync/hours-log/export?employee_id={ivan}&period=2026-10-01", headers=admin_headers)
    assert res.status_code == 200 and "zadachi_2026-10_ivan.petrov.xlsx" in res.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(res.content))
    assert wb.sheetnames == ["По задачам"]                                                # только список, без табеля
    ws = wb.active
    assert [(ws.cell(row=r, column=2).value, ws.cell(row=r, column=5).value) for r in range(4, 8)] == [
        ("ALFA-1", timedelta(hours=4.5)), ("ALFA-2", timedelta(hours=2)),
        ("ALFA-1", timedelta(hours=8)), ("MEDP-7", timedelta(hours=0.5)),
    ]
    assert app_client.get(f"/api/jira-sync/hours-log/export?employee_id={ivan}&period=2026-01-01", headers=admin_headers).status_code == 404
    assert app_client.get(f"/api/jira-sync/hours-log/export?employee_id={uuid.uuid4()}&period=2026-10-01", headers=admin_headers).status_code == 404


def test_employee_timesheet_errors_and_access(app_client, admin_headers, sync_engine):
    ivan, anna = _seed(sync_engine)
    # нет часов за месяц → понятная ошибка, а не пустой файл
    empty = app_client.get(f"/api/statements/hours/employee/export?employee_id={ivan}&period=2026-01-01", headers=admin_headers)
    assert empty.status_code == 404 and "нет дневных часов" in empty.json()["detail"]
    missing = app_client.get(f"/api/statements/hours/employee/export?employee_id={uuid.uuid4()}&period=2026-10-01", headers=admin_headers)
    assert missing.status_code == 404
    assert app_client.get(f"/api/statements/hours/employee/export?employee_id={anna}&period=2026-10-01").status_code in (401, 403)

"""API таблиц проектов («Аутсорс»): правка, защита от синка, расхождения, часы из Jira."""

from __future__ import annotations

import asyncio
import copy
from datetime import date, datetime
from uuid import UUID

from test_outsource_projects import _grid  # фикстура сетки, повторяющая структуру реальной вкладки

from app.services.outsource_projects import parse_project_tab, sync_project_tab

GID = 100001


def _sync(app_client, grid, gid=GID, title="Альфа Ритейл"):
    parsed = parse_project_tab(grid)

    async def run():
        async with app_client.session_factory() as db:
            return await sync_project_tab(db, gid, title, parsed)

    return asyncio.run(run())


def _table(app_client, headers, gid=GID):
    resp = app_client.get(f"/api/outsource-projects/{gid}", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_unsynced_tab_is_404(app_client, admin_headers):
    assert app_client.get("/api/outsource-projects/999", headers=admin_headers).status_code == 404


def test_table_rows_totals_and_computed(app_client, admin_headers):
    _sync(app_client, _grid())
    table = _table(app_client, admin_headers)
    assert table["tab_title"] == "Альфа Ритейл" and table["period_label"] == "01.08-31.08"
    assert len(table["rows"]) == 4
    first = table["rows"][0]
    assert first["person_name"] == "Иван Петров" and first["values"]["client_rate"] == 1000
    assert first["computed"]["bmp_income_rub"] == 184000 and first["computed"]["bmp_result_rub"] == 111500
    assert table["totals"]["bmp_income_hours"] == 283  # 184 + 84 + 10 + 5


def test_edit_recomputes_marks_edited_and_writes_history(app_client, admin_headers):
    _sync(app_client, _grid())
    row = _table(app_client, admin_headers)["rows"][0]

    resp = app_client.patch(
        f"/api/outsource-projects/rows/{row['id']}", json={"client_rate": 1200}, headers=admin_headers
    )
    assert resp.status_code == 200
    edited = resp.json()
    assert "client_rate" in edited["edited_fields"]
    assert edited["computed"]["bmp_income_rub"] == 184 * 1200       # пересчёт после правки ставки

    history = app_client.get(f"/api/outsource-projects/rows/{row['id']}/history", headers=admin_headers).json()
    assert history and history[0]["field"] == "client_rate"
    assert float(history[0]["old_value"]) == 1000 and float(history[0]["new_value"]) == 1200


def test_edit_unknown_field_is_rejected(app_client, admin_headers):
    _sync(app_client, _grid())
    row = _table(app_client, admin_headers)["rows"][0]
    resp = app_client.patch(f"/api/outsource-projects/rows/{row['id']}", json={"bmp_income_rub": 5}, headers=admin_headers)
    assert resp.status_code == 422


def test_sync_does_not_overwrite_edit_and_discrepancy_is_resolved(app_client, admin_headers):
    _sync(app_client, _grid())
    row = _table(app_client, admin_headers)["rows"][0]
    app_client.patch(f"/api/outsource-projects/rows/{row['id']}", json={"client_rate": 1500}, headers=admin_headers)

    changed = copy.deepcopy(_grid())
    changed[2][4] = 1100   # бухгалтер поменял ставку клиента в таблице
    stats = _sync(app_client, changed)
    assert stats["conflicts"] == 1

    after = _table(app_client, admin_headers)["rows"][0]
    assert after["values"]["client_rate"] == 1500                      # наша правка осталась
    assert after["discrepancies"]["client_rate"] == {"mine": 1500.0, "sheet": 1100.0}

    accepted = app_client.post(
        f"/api/outsource-projects/rows/{row['id']}/resolve",
        json={"field": "client_rate", "keep_mine": False}, headers=admin_headers,
    ).json()
    assert accepted["values"]["client_rate"] == 1100 and "client_rate" not in accepted["edited_fields"]
    assert accepted["discrepancies"] == {}


def test_keep_mine_hides_discrepancy_until_sheet_changes(app_client, admin_headers):
    _sync(app_client, _grid())
    row = _table(app_client, admin_headers)["rows"][0]
    app_client.patch(f"/api/outsource-projects/rows/{row['id']}", json={"cost_rate": 700}, headers=admin_headers)

    changed = copy.deepcopy(_grid())
    changed[2][5] = 600
    _sync(app_client, changed)
    kept = app_client.post(
        f"/api/outsource-projects/rows/{row['id']}/resolve",
        json={"field": "cost_rate", "keep_mine": True}, headers=admin_headers,
    ).json()
    assert kept["discrepancies"] == {} and kept["values"]["cost_rate"] == 700

    changed[2][5] = 650   # таблица снова изменилась
    _sync(app_client, changed)
    again = _table(app_client, admin_headers)["rows"][0]
    assert "cost_rate" in again["discrepancies"]


def test_name_appearing_in_sheet_keeps_row_and_edits(app_client, admin_headers):
    blank = copy.deepcopy(_grid())      # две последние строки блока — без ФИО
    _sync(app_client, blank)
    rows = _table(app_client, admin_headers)["rows"]
    target = rows[-1]                   # последняя строка блока (строка листа 6)
    assert target["person_name"] is None
    app_client.patch(f"/api/outsource-projects/rows/{target['id']}", json={"client_rate": 777}, headers=admin_headers)

    named = copy.deepcopy(blank)
    named[5][2] = "Сергей Новиков"   # бухгалтер вписал ФИО
    stats = _sync(app_client, named)
    assert stats["rekeyed"] == 1 and stats["inserted"] == 0

    rows_after = _table(app_client, admin_headers)["rows"]
    assert len(rows_after) == len(rows)                                  # без дубля
    same = next(r for r in rows_after if r["id"] == target["id"])
    assert same["person_name"] == "Сергей Новиков" and same["values"]["client_rate"] == 777


def test_jira_hours_link_suggestion_and_apply(app_client, admin_headers, sync_engine):
    from sqlalchemy.orm import Session

    from app.models import Employee, JiraWorklogSync

    _sync(app_client, _grid())
    with Session(sync_engine) as s:
        emp = Employee(full_name="Иван Петров", email="ivan@example.com", is_active=True)
        s.add(emp)
        s.flush()
        s.add(JiraWorklogSync(employee_id=emp.id, jira_issue_key="ALFA-1", jira_project_key="ALFA",
                              period=date(2026, 8, 1), hours=57.0))   # = факт-расход в таблице
        s.add(JiraWorklogSync(employee_id=emp.id, jira_issue_key="ALFA-2", jira_project_key="ALFA",
                              period=date(2026, 8, 1), hours=3.0))
        s.commit()
        emp_id = str(emp.id)

    table = _table(app_client, admin_headers)
    assert table["jira"]["project_keys"] == ["ALFA"] and table["jira"]["period"] == "2026-08-01"
    assert table["jira"]["total_hours"] == 60.0
    row = next(r for r in table["rows"] if r["person_name"] == "Иван Петров")
    assert row["employee_id"] == emp_id and row["employee_link_source"] == "auto"   # привязка по ФИО
    assert row["jira_hours"] == 60.0
    assert row["jira_suggestion"]["kind"] == "diff"       # в таблице 57, в Jira 60 -> предложить «принять»
    assert row["jira_suggestion"]["current"] == 57.0

    # ручная привязка и отвязка
    other = next(r for r in table["rows"] if r["person_name"] != "Иван Петров")
    linked = app_client.put(
        f"/api/outsource-projects/rows/{other['id']}/employee", json={"employee_id": emp_id}, headers=admin_headers
    ).json()
    assert linked["employee_link_source"] == "manual" and linked["jira_hours"] == 60.0
    cleared = app_client.put(
        f"/api/outsource-projects/rows/{other['id']}/employee", json={"employee_id": None}, headers=admin_headers
    ).json()
    assert cleared["employee_id"] is None and cleared["jira_hours"] is None


def test_apply_jira_hours_fills_only_empty_cells(app_client, admin_headers, sync_engine):
    from sqlalchemy.orm import Session

    from app.models import Employee, JiraWorklogSync

    grid = copy.deepcopy(_grid())
    grid[3][18] = None   # у второй строки (Анна Смирнова) нет часов факт-расхода в таблице
    _sync(app_client, grid)
    with Session(sync_engine) as s:
        a = Employee(full_name="Иван Петров", is_active=True)
        b = Employee(full_name="Анна Смирнова", is_active=True)
        s.add_all([a, b])
        s.flush()
        for emp, hours in ((a, 99.0), (b, 35.0)):
            s.add(JiraWorklogSync(employee_id=emp.id, jira_issue_key="ALFA-9", jira_project_key="ALFA",
                                  period=date(2026, 8, 1), hours=hours))
        s.commit()

    result = app_client.post(f"/api/outsource-projects/{GID}/apply-jira-hours", headers=admin_headers).json()
    assert result["filled"] == 1                              # заполнена только пустая ячейка

    rows = {r["person_name"]: r for r in _table(app_client, admin_headers)["rows"] if r["person_name"]}
    assert rows["Анна Смирнова"]["values"]["fact_expense_hours"] == 35.0
    assert "fact_expense_hours" in rows["Анна Смирнова"]["edited_fields"]   # помечено правленым — синк не сотрёт
    assert rows["Иван Петров"]["values"]["fact_expense_hours"] == 57       # заполненное — не тронуто
    assert rows["Иван Петров"]["jira_suggestion"]["kind"] == "diff"


def test_linking_employee_pulls_hours_and_rate_from_jira(app_client, admin_headers, sync_engine):
    """Привязка сотрудника сразу подставляет часы и ставку из Jira в пустые (или нулевые) ячейки."""
    from sqlalchemy.orm import Session

    from app.models import Employee, JiraDeveloper, JiraWorklogSync

    grid = copy.deepcopy(_grid())
    grid[3][5] = 0     # себес Анны Смирновой в таблице — 0
    grid[3][18] = 0    # часы факт-расхода — 0
    _sync(app_client, grid)
    with Session(sync_engine) as s:
        emp = Employee(full_name="Anna Smirnova", email="anna.smirnova@agency.example", is_active=True)
        s.add(emp)
        s.flush()
        s.add(JiraWorklogSync(employee_id=emp.id, jira_issue_key="ALFA-5", jira_project_key="ALFA",
                              period=date(2026, 8, 1), hours=35.0))
        s.add(JiraDeveloper(issue_key="OP-8", status="In Progress", status_group="active", full_name="Смирнова Анна",
                            email="anna.smirnova@team.example", cost_by_contract=2500, project_name="Альфа Ритейл"))
        s.commit()
        emp_id = str(emp.id)

    row = next(r for r in _table(app_client, admin_headers)["rows"] if r["person_name"] == "Анна Смирнова")
    linked = app_client.put(f"/api/outsource-projects/rows/{row['id']}/employee", json={"employee_id": emp_id},
                            headers=admin_headers).json()
    assert linked["values"]["fact_expense_hours"] == 35.0 and linked["values"]["cost_rate"] == 2500
    assert {"fact_expense_hours", "cost_rate"} <= set(linked["edited_fields"])
    history = app_client.get(f"/api/outsource-projects/rows/{row['id']}/history", headers=admin_headers).json()
    assert any(h["field"] == "cost_rate" and h["changed_by"] == "jira" and float(h["new_value"]) == 2500 for h in history)

    # ненулевые значения не затираются: у Ивана в таблице себес 500 — остаётся, предлагается подсказкой
    ivan = next(r for r in _table(app_client, admin_headers)["rows"] if r["person_name"] == "Иван Петров")
    assert ivan["values"]["cost_rate"] == 500


def test_update_from_jira_creates_months_and_people_and_refreshes(app_client, admin_headers, sync_engine):
    """«Обновить из Jira»: новые месяцы и люди без таблицы — строками из Jira; часы обновляются."""
    from sqlalchemy.orm import Session

    from app.models import Employee, JiraDeveloper, JiraWorklogSync

    _sync(app_client, _grid())
    with Session(sync_engine) as s:
        ivan = Employee(full_name="Иван Петров", email="ivan@example.com", is_active=True)
        boris = Employee(full_name="Борис Новиков", email="boris@agency.example", is_active=True)
        s.add_all([ivan, boris])
        s.flush()
        s.add_all([
            JiraWorklogSync(employee_id=ivan.id, jira_issue_key="ALFA-1", jira_project_key="ALFA",
                            period=date(2026, 9, 1), hours=12.0),      # сентября в таблице нет
            JiraWorklogSync(employee_id=boris.id, jira_issue_key="ALFA-2", jira_project_key="ALFA",
                            period=date(2026, 8, 1), hours=40.0),      # человека нет в августе таблицы
            JiraDeveloper(issue_key="OP-9", status="In Progress", status_group="active", full_name="Новиков Борис",
                          email="boris@team.example", role="QA", cost_by_contract=2200, project_name="Альфа Ритейл"),
        ])
        s.commit()
        ivan_id = str(ivan.id)

    first = app_client.post("/api/outsource-projects/apply-jira-hours", headers=admin_headers).json()
    assert first["created"] == 2

    table = _table(app_client, admin_headers)
    assert "Сентябрь 2026" in table["period_labels"]
    august = {r["person_name"]: r for r in table["rows"]}
    assert august["Борис Новиков"]["source"] == "jira" and august["Борис Новиков"]["values"]["fact_expense_hours"] == 40
    assert august["Борис Новиков"]["role"] == "QA" and august["Борис Новиков"]["values"]["cost_rate"] == 2200
    assert august["Иван Петров"]["source"] == "sheet"                 # строки таблицы не дублируются
    september = app_client.get(f"/api/outsource-projects/{GID}?period_label=Сентябрь 2026", headers=admin_headers).json()
    assert [(r["person_name"], r["source"], r["values"]["fact_expense_hours"]) for r in september["rows"]] == [
        ("Иван Петров", "jira", 12)
    ]
    assert september["rows"][0]["employee_id"] == ivan_id

    # повторный запуск: ничего не дублируется, часы обновляются из Jira
    with Session(sync_engine) as s:
        s.query(JiraWorklogSync).filter_by(jira_issue_key="ALFA-1").update({"hours": 20.0})
        s.commit()
    second = app_client.post("/api/outsource-projects/apply-jira-hours", headers=admin_headers).json()
    assert second["created"] == 0 and second["refreshed"] == 1
    september = app_client.get(f"/api/outsource-projects/{GID}?period_label=Сентябрь 2026", headers=admin_headers).json()
    assert september["rows"][0]["values"]["fact_expense_hours"] == 20

    # синк таблицы строки из Jira не трогает и не помечает «пропавшими»
    _sync(app_client, _grid())
    after = _table(app_client, admin_headers)
    assert all(not r["missing_in_sheet"] for r in after["rows"]) and "Сентябрь 2026" in after["period_labels"]


def test_journal_lists_changes_across_all_projects(app_client, admin_headers, sync_engine):
    from sqlalchemy.orm import Session

    from app.models import OutsourceProjectRow, OutsourceProjectRowHistory

    _sync(app_client, _grid())
    with Session(sync_engine) as s:
        row = s.query(OutsourceProjectRow).filter_by(person_name="Иван Петров").one()
        s.add(OutsourceProjectRowHistory(row_id=row.id, changed_at=datetime(2026, 10, 16, 12, 0), changed_by="jira",
                                         field="cost_rate", old_value="0", new_value="2500", period_label=row.period_label))
        s.commit()
    items = app_client.get("/api/outsource-projects/journal", headers=admin_headers).json()
    assert [(i["tab_title"], i["person_name"], i["field"], i["changed_by"]) for i in items][0] == (
        "Альфа Ритейл", "Иван Петров", "cost_rate", "jira")
    assert app_client.get("/api/outsource-projects/journal?changed_by=sync&tab_gid=1", headers=admin_headers).json() == []


def test_months_and_summary_for_outsource_page(app_client, admin_headers, sync_engine):
    from sqlalchemy.orm import Session

    from app.models import Employee, JiraWorklogSync

    _sync(app_client, _grid())
    with Session(sync_engine) as s:
        boris = Employee(full_name="Борис Новиков", email="boris@agency.example", is_active=True)
        s.add(boris)
        s.flush()
        s.add(JiraWorklogSync(employee_id=boris.id, jira_issue_key="ALFA-2", jira_project_key="ALFA",
                              period=date(2026, 9, 1), hours=40.0))
        s.commit()
    app_client.post("/api/outsource-projects/apply-jira-hours", headers=admin_headers)

    months = app_client.get("/api/outsource-projects/months", headers=admin_headers).json()["months"]
    assert months == ["2026-08-01", "2026-09-01"]                       # сентябрь — только из Jira

    august = app_client.get("/api/outsource-projects/summary?period=2026-08-01", headers=admin_headers).json()
    assert len(august) == 1 and august[0]["tab_title"] == "Альфа Ритейл" and august[0]["rows"] == 4
    assert august[0]["totals"]["bmp_income_hours"] == 283 and august[0]["jira_rows"] == 0

    september = app_client.get("/api/outsource-projects/summary?period=2026-09-15", headers=admin_headers).json()
    assert len(september) == 1 and september[0]["period_label"] == "Сентябрь 2026"
    assert september[0]["jira_rows"] == 1 and september[0]["totals"]["fact_expense_hours"] == 40
    assert app_client.get("/api/outsource-projects/summary?period=2026-10-01", headers=admin_headers).json() == []


def test_accept_all_from_sheet_or_jira_with_dry_run(app_client, admin_headers, sync_engine):
    from sqlalchemy.orm import Session

    from app.models import Employee, JiraWorklogSync

    _sync(app_client, _grid())
    with Session(sync_engine) as s:
        ivan = Employee(full_name="Иван Петров", email="ivan@example.com", is_active=True)
        s.add(ivan)
        s.flush()
        s.add(JiraWorklogSync(employee_id=ivan.id, jira_issue_key="ALFA-1", jira_project_key="ALFA",
                              period=date(2026, 8, 1), hours=60.0))     # в таблице 57
        s.commit()
    row = next(r for r in _table(app_client, admin_headers)["rows"] if r["person_name"] == "Иван Петров")
    # своя правка ставки клиента (в таблице 1000) — расхождение с таблицей
    app_client.patch(f"/api/outsource-projects/rows/{row['id']}", json={"client_rate": 900}, headers=admin_headers)

    def call(**body):
        return app_client.post("/api/outsource-projects/accept-all",
                               json={"tab_gid": GID, "period_label": "01.08-31.08", **body}, headers=admin_headers).json()

    preview = call(prefer="jira", dry_run=True)
    assert preview["rows"] == 1 and preview["from_jira"] == 1 and preview["from_sheet"] == 0   # часы 57 -> 60; ставка не Jira-поле
    after_dry = next(r for r in _table(app_client, admin_headers)["rows"] if r["person_name"] == "Иван Петров")
    assert after_dry["values"]["fact_expense_hours"] == 57 and after_dry["values"]["client_rate"] == 900   # ничего не изменено

    done = call(prefer="jira")
    assert done["from_jira"] == 1
    mid = next(r for r in _table(app_client, admin_headers)["rows"] if r["person_name"] == "Иван Петров")
    assert mid["values"]["fact_expense_hours"] == 60 and mid["values"]["client_rate"] == 900   # своя ставка осталась
    assert "fact_expense_hours" in mid["edited_fields"]

    back = call(prefer="sheet")
    assert back["from_sheet"] == 2                                                              # часы 60 -> 57 и ставка 900 -> 1000
    end = next(r for r in _table(app_client, admin_headers)["rows"] if r["person_name"] == "Иван Петров")
    assert end["values"]["fact_expense_hours"] == 57 and end["values"]["client_rate"] == 1000
    assert end["edited_fields"] == [] and end["discrepancies"] == {}


def test_jira_row_duplicate_is_merged_when_person_gets_linked_to_sheet_row(app_client, admin_headers, sync_engine):
    """Строка из Jira создана, пока человек в таблице не был привязан; после привязки — дубль, убираем."""
    from sqlalchemy.orm import Session

    from app.models import Employee, JiraWorklogSync

    _sync(app_client, _grid())
    with Session(sync_engine) as s:
        emp = Employee(full_name="Совсем Другое", email="x@example.com", is_active=True)   # по ФИО к «Иван Петров» не привяжется
        s.add(emp)
        s.flush()
        s.add(JiraWorklogSync(employee_id=emp.id, jira_issue_key="ALFA-3", jira_project_key="ALFA",
                              period=date(2026, 8, 1), hours=12.0))
        s.commit()
        emp_id = str(emp.id)

    app_client.post("/api/outsource-projects/apply-jira-hours", headers=admin_headers)
    table = _table(app_client, admin_headers)
    assert [r["source"] for r in table["rows"] if r["employee_id"] == emp_id] == ["jira"]      # пока человек не в таблице

    ivan = next(r for r in table["rows"] if r["person_name"] == "Иван Петров")
    app_client.put(f"/api/outsource-projects/rows/{ivan['id']}/employee", json={"employee_id": emp_id}, headers=admin_headers)
    result = app_client.post("/api/outsource-projects/apply-jira-hours", headers=admin_headers).json()
    assert result["merged"] == 1

    rows = [r for r in _table(app_client, admin_headers)["rows"] if r["employee_id"] == emp_id]
    assert [r["source"] for r in rows] == ["sheet"]                                           # дубль из Jira удалён


def test_table_opens_requested_month_not_always_the_first_block(app_client, admin_headers, sync_engine):
    """Клик по клиенту в сентябре должен открывать сентябрь, а не первый блок таблицы (август)."""
    from sqlalchemy.orm import Session

    from app.models import Employee, JiraWorklogSync

    _sync(app_client, _grid())

    def get(**params):
        return app_client.get(f"/api/outsource-projects/{GID}", params=params, headers=admin_headers).json()

    august = get(period="2026-08-15")
    assert august["period_label"] == "01.08-31.08" and august["month_found"] is True
    missing = get(period="2026-09-01")
    assert missing["month_found"] is False and missing["period_label"] == "01.08-31.08"   # сентября у проекта пока нет

    with Session(sync_engine) as s:
        boris = Employee(full_name="Борис Новиков", email="boris@agency.example", is_active=True)
        s.add(boris)
        s.flush()
        s.add(JiraWorklogSync(employee_id=boris.id, jira_issue_key="ALFA-2", jira_project_key="ALFA",
                              period=date(2026, 9, 1), hours=40.0))
        s.commit()
    app_client.post("/api/outsource-projects/apply-jira-hours", headers=admin_headers)

    september = get(period="2026-09-01")
    assert september["period_label"] == "Сентябрь 2026" and september["month_found"] is True
    assert [r["person_name"] for r in september["rows"]] == ["Борис Новиков"]
    assert get(period_label="01.08-31.08", period="2026-09-01")["period_label"] == "01.08-31.08"   # точная метка главнее
    assert get()["month_found"] is None


def test_totals_if_from_sheet_and_if_from_jira(app_client, admin_headers, sync_engine):
    """«Итого» по трём источникам: наши значения, таблица бухгалтера, Jira — чтобы сверять таблицу в целом."""
    from sqlalchemy.orm import Session

    from app.models import Employee, JiraWorklogSync

    _sync(app_client, _grid())
    base = _table(app_client, admin_headers)
    assert base["totals"] == base["sheet_totals"] and base["jira_totals"] is not None      # правок ещё нет: наш итог = таблица
    row = next(r for r in base["rows"] if r["person_name"] == "Иван Петров")
    app_client.patch(f"/api/outsource-projects/rows/{row['id']}", json={"fact_expense_hours": 100}, headers=admin_headers)

    with Session(sync_engine) as s:
        ivan = Employee(full_name="Иван Петров", email="ivan@example.com", is_active=True)
        s.add(ivan)
        s.flush()
        s.add(JiraWorklogSync(employee_id=ivan.id, jira_issue_key="ALFA-1", jira_project_key="ALFA",
                              period=date(2026, 8, 1), hours=60.0))                          # в таблице 57, у нас 100
        s.commit()

    table = _table(app_client, admin_headers)
    ours, sheet, jira = table["totals"], table["sheet_totals"], table["jira_totals"]
    assert ours["fact_expense_hours"] - sheet["fact_expense_hours"] == 43                    # 100 против 57
    assert jira["fact_expense_hours"] - sheet["fact_expense_hours"] == 3                     # 60 против 57
    assert ours["fact_expense_rub"] - sheet["fact_expense_rub"] == 43 * 500                  # рубли пересчитаны теми же формулами
    assert ours["bmp_income_hours"] == sheet["bmp_income_hours"] == jira["bmp_income_hours"]  # прочее не меняется


def test_row_exposes_sheet_values_and_cells_for_context_menu(app_client, admin_headers):
    _sync(app_client, _grid())
    row = next(r for r in _table(app_client, admin_headers)["rows"] if r["person_name"] == "Иван Петров")
    assert row["sheet_values"]["fact_expense_hours"] == 57 and row["sheet_values"]["cost_rate"] == 500
    assert row["sheet_cells"]["fact_expense_hours"] == f"S{row['position']}"                # ячейка в таблице бухгалтера
    assert row["sheet_cells"]["person_name"] == f"C{row['position']}"
    table = _table(app_client, admin_headers)
    assert table["jira"] is None or "base_url" in table["jira"]


def test_monthly_staff_rate_is_shown_but_not_converted_to_hourly(app_client, admin_headers, sync_engine):
    """Связь с Jira видна и у тех, у кого в карточке «Сотрудник» только месячная ставка: она показывается, но в «Себес» (₽/ч) не подставляется."""
    from sqlalchemy.orm import Session

    from app.models import Employee, JiraStaff

    _sync(app_client, _grid())
    with Session(sync_engine) as s:
        s.add(JiraStaff(issue_key="STAFF-51", status="Работает", status_group="working", full_name="Иван Петров",
                        rate_raw="107 000", rate_amount=107000, rate_unit="month"))
        s.add(Employee(full_name="Иван Петров", email="ivan@example.com", is_active=True, jira_staff_key="STAFF-51",
                       jira_link_source="manual"))
        s.commit()
    row = next(r for r in _table(app_client, admin_headers)["rows"] if r["person_name"] == "Иван Петров")
    assert row["jira_rate"] is None and row["jira_rate_suggestion"] is None                  # в ₽/ч не пересчитываем
    assert row["jira_rate_info"] == {"issue_key": "STAFF-51", "amount": 107000.0, "unit": "month"}
    anna = next(r for r in _table(app_client, admin_headers)["rows"] if r["person_name"] == "Анна Смирнова")
    assert anna["jira_rate_info"] is None


def test_jira_links_admin_only_write(app_client, admin_headers, accountant_headers):
    assert app_client.get("/api/outsource-projects/jira-links/all", headers=accountant_headers).status_code == 200
    assert app_client.put(
        "/api/outsource-projects/jira-links/GAMMA", json={"tab_gid": 1}, headers=accountant_headers
    ).status_code == 403
    ok = app_client.put("/api/outsource-projects/jira-links/gamma", json={"tab_gid": 1}, headers=admin_headers)
    assert ok.status_code == 200 and ok.json()["jira_project_key"] == "GAMMA"   # ключ приводится к верхнему регистру

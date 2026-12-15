"""Импорт таблицы проекта по ссылке / из файла (#60)."""

from __future__ import annotations

import csv
import io

import pytest
from openpyxl import Workbook

from app.services.table_import import (
    ImportError_,
    grids_from_csv,
    grids_from_file,
    mark_as_import,
    parse_spreadsheet_url,
    pick_parsed,
)
from test_api_outsource_projects import GID, _sync, _table
from test_outsource_projects import _grid


def _xlsx(sheets: dict[str, list[list]]) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    for title, rows in sheets.items():
        ws = wb.create_sheet(title)
        for row in rows:
            ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _csv(rows: list[list], delimiter=";") -> bytes:
    buf = io.StringIO()
    csv.writer(buf, delimiter=delimiter).writerows([["" if c is None else c for c in r] for r in rows])
    return buf.getvalue().encode("utf-8-sig")


def test_parse_spreadsheet_url():
    sid, gid = parse_spreadsheet_url("https://docs.google.com/spreadsheets/d/1AbC-xyz_9/edit?gid=123#gid=123")
    assert sid == "1AbC-xyz_9" and gid == 123
    assert parse_spreadsheet_url("https://docs.google.com/spreadsheets/d/1AbC/edit") == ("1AbC", None)
    with pytest.raises(ImportError_):
        parse_spreadsheet_url("https://example.com/file")


def test_xlsx_and_csv_files_are_parsed_like_a_project_tab():
    xlsx = grids_from_file("Клиент.xlsx", _xlsx({"Альфа Ритейл": _grid()}))
    title, parsed = pick_parsed(xlsx, "Альфа Ритейл")
    assert title == "Альфа Ритейл" and len(parsed) == 4 and parsed[0].person_name == "Иван Петров"

    csv_grids = grids_from_csv(_csv(_grid()))
    _, parsed_csv = pick_parsed(csv_grids, "Любой")
    assert len(parsed_csv) == 4 and parsed_csv[0].inputs["fact_expense_hours"] == 57       # числа из CSV разобраны


def test_pick_parsed_prefers_project_name_and_asks_when_ambiguous():
    grids = {"Прочее": [["x", "y"]], "Альфа Ритейл": _grid(), "Копия": _grid()}
    assert pick_parsed(grids, "Альфа Ритейл")[0] == "Альфа Ритейл"
    with pytest.raises(ImportError_, match="несколько"):
        pick_parsed({"A": _grid(), "B": _grid()}, "Другой")
    assert pick_parsed({"A": _grid(), "B": _grid()}, "Другой", sheet="B")[0] == "B"
    with pytest.raises(ImportError_, match="Не нашёл"):
        pick_parsed({"Пусто": [["a"]]}, "Альфа Ритейл")
    with pytest.raises(ImportError_, match="нет вкладки"):
        pick_parsed({"A": _grid()}, "Альфа Ритейл", sheet="Нет такой")


def test_unsupported_and_oversized_files_are_rejected():
    with pytest.raises(ImportError_, match="xlsx"):
        grids_from_file("a.pdf", b"123")
    with pytest.raises(ImportError_, match="5 МБ"):
        grids_from_file("a.csv", b"0" * (5 * 1024 * 1024 + 1))
    with pytest.raises(ImportError_, match="открыть"):
        grids_from_file("a.xlsx", b"not an xlsx")


def test_mark_as_import_is_idempotent():
    parsed = mark_as_import(pick_parsed({"A": _grid()}, "A")[1])
    keys = [p.row_key for p in parsed]
    assert all(k.startswith("import:") for k in keys)
    assert [p.row_key for p in mark_as_import(parsed)] == keys


# ── API ───────────────────────────────────────────────────────────────────

def _post(app_client, headers, content: bytes, name="файл.xlsx", **data):
    return app_client.post(
        f"/api/outsource-projects/{GID}/import", data=data, files={"file": (name, content)}, headers=headers
    )


def test_import_dry_run_then_apply_keeps_main_sync_rows_untouched(app_client, admin_headers):
    _sync(app_client, _grid())                                                             # основная таблица: 4 строки августа
    sept = _grid()
    sept[2][0] = "01.09-30.09"
    sept[2][2] = "Борис Новиков"
    for row in sept[3:6]:
        row[0] = ""
    content = _xlsx({"Альфа Ритейл": sept})

    preview = _post(app_client, admin_headers, content, dry_run="true").json()
    assert preview["dry_run"] is True and preview["inserted"] >= 1 and preview["periods"] == ["01.09-30.09"]
    assert "01.09-30.09" not in _table(app_client, admin_headers)["period_labels"]         # предпросмотр ничего не записал

    done = _post(app_client, admin_headers, content).json()
    assert done["dry_run"] is False and done["inserted"] == preview["inserted"]
    table = app_client.get(f"/api/outsource-projects/{GID}", params={"period_label": "01.09-30.09"}, headers=admin_headers).json()
    names = {r["person_name"]: r for r in table["rows"] if r["person_name"]}
    assert names["Борис Новиков"]["source"] == "import" and names["Борис Новиков"]["sheet_cells"] == {}

    # основная синхронизация: строки импорта не пропадают, август не тронут
    _sync(app_client, _grid())
    after = app_client.get(f"/api/outsource-projects/{GID}", params={"period_label": "01.09-30.09"}, headers=admin_headers).json()
    assert after["rows"] and all(not r["missing_in_sheet"] for r in after["rows"])
    august = _table(app_client, admin_headers)
    assert len(august["rows"]) == 4 and all(not r["missing_in_sheet"] for r in august["rows"])

    again = _post(app_client, admin_headers, content).json()                              # повторная загрузка не дублирует
    assert again["inserted"] == 0 and again["unchanged"] >= 1


def test_import_errors_are_human_readable(app_client, admin_headers):
    _sync(app_client, _grid())
    no_source = app_client.post(f"/api/outsource-projects/{GID}/import", data={}, headers=admin_headers)
    assert no_source.status_code == 422 and "ссылку" in no_source.json()["detail"]
    bad_url = app_client.post(f"/api/outsource-projects/{GID}/import", data={"url": "https://example.com"}, headers=admin_headers)
    assert bad_url.status_code == 422 and "Google" in bad_url.json()["detail"]
    bad_file = _post(app_client, admin_headers, b"hello", name="a.pdf")
    assert bad_file.status_code == 422
    unknown = app_client.post("/api/outsource-projects/999/import", data={"url": "x"}, headers=admin_headers)
    assert unknown.status_code == 404

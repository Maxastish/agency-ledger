"""Реестр платежей (#75): ведомость в формате шаблона бухгалтера — значения, ввод полей, выгрузки."""

from __future__ import annotations

import io
from datetime import date

from openpyxl import load_workbook

from app.services import payment_register as reg
from test_api_employees_payroll import _employee, _period, _tax
from test_statements import _create, _entry


def test_short_name_and_department_and_period():
    assert reg.short_name("Романова Елена Ивановна") == "Романова Е."
    assert reg.short_name("романова елена") == "романова Е."
    assert reg.short_name("Oleg Sokolov") == "Oleg Sokolov"          # латиницу не угадываем
    assert reg.short_name("Мегафон") == "Мегафон"
    assert reg.department_label("Аутстафф команда") == "Аутстафф"
    assert reg.department_label("аутсорс") == "Аутсорс"
    assert reg.department_label("HR") == "БЭК" and reg.department_label("Финансы") == "БЭК"
    assert reg.department_label(None) == "-" and reg.department_label("  ") == "-"
    assert reg.period_label(date(2026, 9, 1)) == "09.26" and reg.period_label(date(2027, 1, 1)) == "01.27"
    assert reg.register_title(date(2026, 9, 25)) == "Реестр расходных операций на 25.09.2026 (ПТ)"


def test_lists_follow_requirements():
    assert set(reg.LEGAL_ENTITIES) == {"ООО", "ИП", "-"}
    assert reg.SOURCES == ("СС", "ВКЛ")


def _seed_register(client, headers):
    _tax(client, headers, "ip", 6)
    _tax(client, headers, "self_employed", 0)
    ivan = _employee(client, headers, name="Иванов Иван Петрович", email="i@x.ru", department="Аутстафф")
    anna = _employee(client, headers, name="Ким Анна", department="HR")
    _period(client, headers, ivan["id"], "2026-01-01", amount=100000, employment_type="ip")
    _period(client, headers, anna["id"], "2026-01-01", amount=80000, employment_type="self_employed")
    _entry(client, headers, ivan["id"])
    _entry(client, headers, anna["id"])
    return ivan, anna


def _detail(client, headers, sid):
    return client.get(f"/api/statements/{sid}", headers=headers).json()


def test_detail_has_register_defaults_and_options(app_client, admin_headers):
    _seed_register(app_client, admin_headers)
    sid = _create(app_client, admin_headers).json()["id"]
    data = _detail(app_client, admin_headers, sid)
    ivan = next(l for l in data["lines"] if l["full_name"].startswith("Иванов"))["register"]
    assert ivan["name"] == "Иванов И." and ivan["department"] == "Аутстафф" and ivan["amount"] == 94000
    assert ivan["legal_entity"] == "-" and ivan["source"] == "" and ivan["platform"] == "-"
    assert ivan["paid"] == "Неоплачено" and ivan["paid_date"] is None
    assert ivan["payment_type"] == "Оклад" and ivan["cooperation_type"] == "ИП" and ivan["period"] == "08.26"
    anna = next(l for l in data["lines"] if l["full_name"].startswith("Ким"))["register"]
    assert anna["department"] == "БЭК" and anna["cooperation_type"] == "СЗ"
    assert data["register_options"]["source"] == ["СС", "ВКЛ"] and data["register_options"]["legal_entity"] == ["ООО", "ИП", "-"]
    assert data["register_title"].startswith("Реестр расходных операций на ")


def test_edit_line_validate_bulk_and_lock(app_client, admin_headers, accountant_headers):
    _seed_register(app_client, admin_headers)
    sid = _create(app_client, admin_headers).json()["id"]
    lines = _detail(app_client, admin_headers, sid)["lines"]
    first, second = lines[0]["id"], lines[1]["id"]

    ok = app_client.patch(
        f"/api/statements/{sid}/lines/{first}", headers=accountant_headers,
        json={"legal_entity": "ООО", "source": "ВКЛ", "comment": "  аванс  ", "docs_url": "https://x.test/doc", "cooperation_type": "ГПХ (РБ)"},
    )
    assert ok.status_code == 200 and ok.json()["legal_entity"] == "ООО" and ok.json()["source"] == "ВКЛ"
    assert ok.json()["comment"] == "аванс" and ok.json()["cooperation_type"] == "ГПХ (РБ)"
    assert app_client.patch(f"/api/statements/{sid}/lines/{first}", json={"legal_entity": "ЗАО"}, headers=admin_headers).status_code == 422
    assert app_client.patch(f"/api/statements/{sid}/lines/{first}", json={"source": "ВКЛ ПСБ"}, headers=admin_headers).status_code == 422
    assert app_client.patch(f"/api/statements/{sid}/lines/{first}", json={"payment_type": "Премия"}, headers=admin_headers).status_code == 422
    # сброс к умолчанию и частичное обновление не трогает остальные поля
    reset = app_client.patch(f"/api/statements/{sid}/lines/{first}", json={"comment": ""}, headers=admin_headers).json()
    assert reset["comment"] == "" and reset["legal_entity"] == "ООО"

    bulk = app_client.patch(f"/api/statements/{sid}/lines", json={"legal_entity": "ИП", "source": "СС"}, headers=admin_headers)
    assert bulk.json() == {"updated": 2}
    after = _detail(app_client, admin_headers, sid)["lines"]
    assert {l["register"]["legal_entity"] for l in after} == {"ИП"} and {l["register"]["source"] for l in after} == {"СС"}
    assert app_client.patch(f"/api/statements/{sid}/lines/{second}", json={"comment": "x"}, headers=admin_headers).status_code == 200
    assert app_client.patch(f"/api/statements/{sid}/lines/00000000-0000-0000-0000-000000000000", json={"comment": "x"}, headers=admin_headers).status_code == 404

    # поля сохраняются при «Обновить из начислений»
    assert app_client.post(f"/api/statements/{sid}/refresh", headers=admin_headers).status_code == 200
    kept = _detail(app_client, admin_headers, sid)["lines"]
    assert {l["register"]["legal_entity"] for l in kept} == {"ИП"} and {l["register"]["source"] for l in kept} == {"СС"}
    first = kept[0]["id"]                                                  # строки пересобраны — id новые

    # оплаченную ведомость править нельзя
    assert app_client.post(f"/api/statements/{sid}/approve", headers=admin_headers).status_code == 200
    assert app_client.patch(f"/api/statements/{sid}/lines/{first}", json={"comment": "y"}, headers=admin_headers).status_code == 200
    assert app_client.post(f"/api/statements/{sid}/pay", json={"paid_date": "2026-09-05"}, headers=admin_headers).status_code == 200
    locked = app_client.patch(f"/api/statements/{sid}/lines/{first}", json={"comment": "z"}, headers=admin_headers)
    assert locked.status_code == 409 and "оплачена" in locked.json()["detail"]
    assert app_client.patch(f"/api/statements/{sid}/lines", json={"source": "СС"}, headers=admin_headers).status_code == 409
    paid_row = _detail(app_client, admin_headers, sid)["lines"][0]["register"]
    assert paid_row["paid"] == "Оплачено" and paid_row["paid_date"] == "2026-09-05"


def test_xlsx_follows_the_template(app_client, admin_headers):
    _seed_register(app_client, admin_headers)
    sid = _create(app_client, admin_headers).json()["id"]
    lines = _detail(app_client, admin_headers, sid)["lines"]
    app_client.patch(f"/api/statements/{sid}/lines", json={"legal_entity": "ООО", "source": "СС"}, headers=admin_headers)
    app_client.patch(f"/api/statements/{sid}/lines/{lines[0]['id']}", json={"docs_url": "https://x.test/doc", "comment": "Тест"}, headers=admin_headers)
    app_client.post(f"/api/statements/{sid}/approve", headers=admin_headers)
    app_client.post(f"/api/statements/{sid}/pay", json={"paid_date": "2026-09-25"}, headers=admin_headers)

    resp = app_client.get(f"/api/statements/{sid}/export?format=xlsx", headers=admin_headers)
    wb = load_workbook(io.BytesIO(resp.content))
    assert wb.sheetnames == ["Реестр", "Расчёт"]
    ws = wb["Реестр"]
    assert ws["A1"].value == "AgencyLedger" and ws["A2"].value == "Реестр расходных операций на 25.09.2026 (ПТ)" and ws["M2"].value == "руб."
    head = [c.value for c in ws[3]]
    assert head[:3] == ["ФИО", "Отдел", "Сумма, руб."] and head[3] == "Юр лицо" and head[5] == "Факт оплаты"
    assert head[6] == "Платформа СЗ" and head[7] == "Дата исполнения платежа" and head[10] == "Период расчета" and head[12] == "Ссылка на документы"
    row = [c.value for c in ws[4]]
    assert row[0] == "Иванов И." and row[1] == "Аутстафф" and row[2] == 94000 and row[3] == "ООО" and row[4] == "СС"
    assert row[5] == "Оплачено" and row[7].date() == date(2026, 9, 25) and row[8] == "Оклад" and row[9] == "ИП" and row[10] == "08.26"
    assert row[11] == "Тест" and row[12] == "https://x.test/doc"
    assert ws["C6"].value == "=SUM(C4:C5)"
    assert ws["A8"].value == "Общая сумма реестра, руб" and ws["C8"].value == "=C6"
    assert ws["A9"].value == "Общая сумма реестра ООО, руб." and ws["C9"].value == '=SUMIF(D4:D5,"ООО",C4:C5)'
    lists = {str(dv.sqref): dv.formula1 for dv in ws.data_validations.dataValidation}
    assert lists["D4:D5"] == '"ООО,ИП,-"'
    assert lists["E4:E5"] == '"СС,ВКЛ"' and lists["F4:F5"] == '"Оплачено,Неоплачено"'
    assert lists["I4:I5"] == '"Оклад,Бонусы,Тестовое"' and lists["G4:G5"] == '"Консоль,-"'
    calc = [[c.value for c in r] for r in wb["Расчёт"].iter_rows()]
    assert calc[-1][1] == "Итого" and calc[-1][-1] == 174000


def test_csv_and_pdf_use_register_columns(app_client, admin_headers):
    _seed_register(app_client, admin_headers)
    sid = _create(app_client, admin_headers).json()["id"]
    text = app_client.get(f"/api/statements/{sid}/export?format=csv", headers=admin_headers).content.decode("utf-8-sig")
    lines = text.splitlines()
    assert lines[0] == "AgencyLedger" and lines[1].startswith("Реестр расходных операций на ")
    assert lines[2].split(";")[:3] == ["ФИО", "Отдел", "Сумма, руб."] and "Неоплачено" in text and "Иванов И." in text
    assert "Итого;;174000.0" in text
    pdf = app_client.get(f"/api/statements/{sid}/export?format=pdf", headers=admin_headers)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF") and len(pdf.content) > 2000

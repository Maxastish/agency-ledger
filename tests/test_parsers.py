"""
Фикстурные тесты парсеров Google-таблиц (`app/services/sheets_client.py`).

Парсеры — самая хрупкая часть: заголовки матчатся по алиасам, колонки
могут сдвинуться, месяц берётся то из колонки, то из строки-разделителя,
ошибочные ячейки (`#REF!`) должны давать `parse_warnings` + `None`, а не
выдуманное число. Здесь синтетические строки (без реальных данных),
проверяющие эти инварианты.
"""

from __future__ import annotations

from datetime import date

from app.services.sheets_client import (
    COMPANY_PNL_SUMMARY_SECTION,
    _parse_number,
    _parse_period_from_company_pnl_tab,
    _parse_summary_block_period,
    _services_tab_period,
    _shape_tab_grid,
    current_company_pnl_tab,
    parse_company_pnl,
    parse_outsource_budget,
    parse_outstaff_pnl,
    parse_services_budget,
)


# ── helpers ──────────────────────────────────────────────────────────────────

def test_parse_number_error_token_becomes_warning_not_value():
    warnings: list[dict] = []
    assert _parse_number("#REF!", warnings, "БМП: Доход") is None
    assert warnings == [{"column": "БМП: Доход", "raw_value": "#REF!"}]


def test_parse_number_formats():
    w: list[dict] = []
    assert _parse_number(1234.5, w, "x") == 1234.5
    assert _parse_number("1 234,56", w, "x") == 1234.56
    assert _parse_number("", w, "x") is None
    assert _parse_number(None, w, "x") is None
    assert w == []


# ── parse_outstaff_pnl ───────────────────────────────────────────────────────

def _outstaff_rows() -> list[list]:
    return [
        # верхняя строка шапки: одиночные поля + групповые заголовки
        ["Специалист", "Менеджер", "Проект", "Заказчик", "Стек", "Месяц", "БМП", "", "ОП", ""],
        # нижняя строка шапки: подписи внутри групп
        ["", "", "", "", "", "", "Часы", "Доход без НДС", "Часы", "Доход без НДС"],
        # разделитель месяца (формат PnL_2026)
        ["Август (168 ч.)", "", "", "", "", "", "", "", "", ""],
        ["Иванов И.", "Петрова", "ProjA", "ClientA", "Python", "", 100, 500000, 90, 480000],
        # #REF! в ячейке -> warning + None, строка всё равно попадает
        ["Сидоров С.", "Петрова", "ProjB", "Go", "", "август", "#REF!", 300000, 80, 290000],
        ["Итого", "", "", "", "", "", 999, 999, 999, 999],
    ]


def test_outstaff_skips_itogo_and_parses_two_rows():
    parsed = parse_outstaff_pnl(_outstaff_rows(), 2026, "PnL_2026")
    assert len(parsed) == 2
    assert all(p.period == date(2026, 8, 1) for p in parsed)


def test_outstaff_month_from_divider_and_from_column():
    parsed = parse_outstaff_pnl(_outstaff_rows(), 2026, "PnL_2026")
    assert parsed[0].natural_key == (date(2026, 8, 1), "Иванов И.", "ProjA", "Python")
    assert parsed[0].values["bmp_hours"] == 100.0
    assert parsed[0].values["op_revenue"] == 480000.0


def test_outstaff_error_cell_gives_warning_not_number():
    parsed = parse_outstaff_pnl(_outstaff_rows(), 2026, "PnL_2026")
    row = parsed[1]
    assert row.values["bmp_hours"] is None
    assert any(w["raw_value"] == "#REF!" for w in row.parse_warnings)


def test_outstaff_bare_month_divider_format():
    """PnL_2025: разделитель без '(168 ч.)' — просто 'ОКТЯБРЬ'."""
    rows = _outstaff_rows()
    rows[2] = ["ОКТЯБРЬ", "", "", "", "", "", "", "", "", ""]
    parsed = parse_outstaff_pnl(rows, 2025, "PnL_2025")
    assert parsed[0].period == date(2025, 10, 1)


# ── parse_outsource_budget ───────────────────────────────────────────────────

def _budget_rows() -> list[list]:
    return [
        [
            "Согласованные работы", "Клиент", "Дата начала", "Дата конца",
            "БМП доход", "Факт доход", "Факт доход (согласовано с заказчиком)",
        ],
        # строка-заголовок месяца делит строку с первым клиентом
        ["август_26", "ClientA", "", "", 100000, 90000, 80000],
        ["Работа X", "ClientB", "01.08.2026", "", 200000, 190000, 150000],
        ["Итого", None, None, None, 300000, 280000, 230000],
    ]


def test_budget_month_from_header_row_and_itogo_skipped():
    parsed = parse_outsource_budget(_budget_rows())
    assert len(parsed) == 2
    assert all(p.period == date(2026, 8, 1) for p in parsed)


def test_budget_fact_income_agreed_parsed():
    parsed = parse_outsource_budget(_budget_rows())
    b = next(p for p in parsed if p.natural_key[1] == "ClientB")
    assert b.natural_key == (date(2026, 8, 1), "ClientB", "Работа X")
    assert b.values["fact_income_agreed"] == 150000.0
    assert b.parse_warnings == []


# ── parse_company_pnl ────────────────────────────────────────────────────────

def _company_pnl_rows() -> list[list]:
    return [
        ["", "ПЕРЕД ЗАПОЛНЕНИЕМ ОЗНАКОМЬСЯ С ЛЕГЕНДОЙ"],
        # K2 (индекс 10) — метка периода правого блока, отдельного от вкладки
        ["", "Август_26", "БМП", "ОПП", "Факт", "Дельта", "", "", "", "", "дек.-25", "БМП", "ОПП", "Факт"],
        ["", "Аутстафф", "", "", "", "", "", "", "", "", "Выручка всего", 2500667, 2957357, 1048810],
        ["", "Доход", 1624000, 1482000, 734000],
        ["", "Прямые расходы: ФОТ + налоги", "#REF!", 741000, 367000],  # ошибка в источнике
        [""],  # пустая строка-разделитель
        ["", "Проектная деятельность"],
        ["", "Доход", 876667, 1475357, 314810],
    ]


def test_company_pnl_section_headers_and_metrics():
    parsed = parse_company_pnl(_company_pnl_rows(), date(2026, 8, 1), "Август_26")
    left_block = [p for p in parsed if p.natural_key[1] != COMPANY_PNL_SUMMARY_SECTION]
    assert len(left_block) == 3
    assert left_block[0].natural_key == (date(2026, 8, 1), "Аутстафф", "Доход")
    assert left_block[0].values["bmp"] == 1624000.0
    assert left_block[2].natural_key == (date(2026, 8, 1), "Проектная деятельность", "Доход")


def test_company_pnl_summary_block_own_period_not_tab_period():
    """Правый блок ("дек.-25") — свой период, ОТЛИЧНЫЙ от периода вкладки
    ("Август_26" -> 2026-08-01), не должен привязываться к period вкладки."""
    parsed = parse_company_pnl(_company_pnl_rows(), date(2026, 8, 1), "Август_26")
    summary_rows = [p for p in parsed if p.natural_key[1] == COMPANY_PNL_SUMMARY_SECTION]
    assert len(summary_rows) == 1
    row = summary_rows[0]
    assert row.period == date(2025, 12, 1)
    assert row.natural_key == (date(2025, 12, 1), COMPANY_PNL_SUMMARY_SECTION, "Выручка всего")
    assert row.values["bmp"] == 2500667.0
    assert row.values["fact"] == 1048810.0


def test_summary_block_period_label_parsing():
    assert _parse_summary_block_period("дек.-25") == date(2025, 12, 1)
    assert _parse_summary_block_period("авг-26") == date(2026, 8, 1)
    assert _parse_summary_block_period("не период") is None


def test_company_pnl_summary_block_unrecognized_label_skipped_not_guessed():
    """Если метку периода правого блока не удалось распознать — блок просто
    пропускается, а не привязывается к period вкладки (это было бы
    фальсификацией периода)."""
    rows = _company_pnl_rows()
    rows[1][10] = "непонятная метка"
    parsed = parse_company_pnl(rows, date(2026, 8, 1), "Август_26")
    assert all(p.natural_key[1] != COMPANY_PNL_SUMMARY_SECTION for p in parsed)


def test_company_pnl_error_cell_gives_warning_not_value():
    parsed = parse_company_pnl(_company_pnl_rows(), date(2026, 8, 1), "Август_26")
    row = next(p for p in parsed if p.values["opp"] == 741000.0)
    assert row.values["bmp"] is None
    assert any(w["raw_value"] == "#REF!" for w in row.parse_warnings)


def test_company_pnl_tab_name_period_parsing():
    assert _parse_period_from_company_pnl_tab("Август_26") == date(2026, 8, 1)
    assert _parse_period_from_company_pnl_tab("не похоже на вкладку") is None


def test_current_company_pnl_tab_computed_from_date():
    assert current_company_pnl_tab(date(2026, 9, 5)) == "Сентябрь_26"
    assert current_company_pnl_tab(date(2027, 1, 1)) == "Январь_27"


# ── Бюджет сервисов ──────────────────────────────────────────────────────────

def test_services_tab_period_only_monthly_tabs():
    assert _services_tab_period("Октябрь 2026") == date(2026, 10, 1)
    assert _services_tab_period("  март 2026 ") == date(2026, 3, 1)
    assert _services_tab_period("Шаблон") is None
    assert _services_tab_period("PnL") is None


def _services_rows() -> list[list]:
    return [
        ["Сервис", "Описание сервиса", "Дата оплаты (срок)", "Валюта", "Цена за единицу", "кол-во",
         "Сумма в рублях", "Курс", "Сумма к оплате", "Источник оплаты", "Статус оплаты"],
        ["ChatGPT", "Отдел разработки", "06.10.2026", "usd", "", 1, 10390, 103.9, 100, "ИП", ""],
        ["google", "", "06.10.2026", "usd", 8.4, 37, 32292.12, 103.9, "#REF!", "ИП", "оплачено"],
        [],
        ["", "", "", "", "", "Итого:", 151606.71],  # итоговая строка: колонка «Сервис» пуста
    ]


def test_parse_services_budget_rows_and_totals_skipped():
    rows = parse_services_budget(_services_rows(), "Октябрь 2026")
    assert [r.natural_key for r in rows] == [
        (date(2026, 10, 1), "ChatGPT", "Отдел разработки"),
        (date(2026, 10, 1), "google", None),
    ]
    first, second = rows
    assert first.values["due_date"] == date(2026, 10, 6)  # заголовок «Дата оплаты (срок)» распознан
    assert first.values["amount_to_pay"] == 100
    assert first.values["payment_status"] is None  # пусто в источнике — не выдумываем статус
    assert second.values["payment_status"] == "оплачено"


def test_parse_services_budget_error_cell_is_warning_not_value():
    second = parse_services_budget(_services_rows(), "Октябрь 2026")[1]
    assert second.values["amount_to_pay"] is None
    assert any(w["raw_value"] == "#REF!" for w in second.parse_warnings)


# ── просмотр вкладки клиента на сайте ─────────────────────────────────────

def test_shape_tab_grid_trims_empty_tail_and_pads_rows():
    raw = [["Клиент", "Сумма"], ["Мед-Плюс", "1 000,00 ₽", ""], [], ["", "  "], []]
    shaped = _shape_tab_grid(raw)
    assert shaped["rows"] == [["Клиент", "Сумма"], ["Мед-Плюс", "1 000,00 ₽"]]
    assert shaped["total_rows"] == 2 and shaped["total_cols"] == 2
    assert shaped["truncated"] is False


def test_shape_tab_grid_empty_sheet():
    shaped = _shape_tab_grid([])
    assert shaped["rows"] == [] and shaped["truncated"] is False


def test_shape_tab_grid_truncates_huge_sheet():
    raw = [[str(i)] * 3 for i in range(1000)]
    shaped = _shape_tab_grid(raw)
    assert len(shaped["rows"]) == 400
    assert shaped["total_rows"] == 1000 and shaped["truncated"] is True


# ── агрегация часов Jira по уже прочитанным worklog задачи ───────────────

def test_daily_hours_from_entries_filters_author_and_period():
    from datetime import date as d

    from app.services.jira_client import daily_hours_from_entries

    entries = [
        ("ivan@x.ru", d(2026, 9, 1), 3600),
        ("ivan@x.ru", d(2026, 9, 1), 1800),   # два worklog в один день суммируются
        ("ivan@x.ru", d(2026, 8, 31), 7200),  # вне периода
        ("anna@x.ru", d(2026, 9, 2), 3600),   # другой автор
    ]
    result = daily_hours_from_entries(entries, "Ivan@X.ru", d(2026, 9, 1), d(2026, 9, 30))
    assert result == {d(2026, 9, 1): 1.5}


def test_daily_hours_from_entries_empty():
    from datetime import date as d

    from app.services.jira_client import daily_hours_from_entries

    assert daily_hours_from_entries([], "a@b.c", d(2026, 9, 1), d(2026, 9, 30)) == {}


def test_explain_jira_error_401_mentions_token():
    import httpx

    from app.services.jira_client import explain_jira_error

    request = httpx.Request("GET", "https://x.atlassian.net/rest/api/3/worklog/updated")
    exc = httpx.HTTPStatusError("401", request=request, response=httpx.Response(401, request=request))
    assert "токен" in explain_jira_error(exc)
    assert "JIRA_API_TOKEN" in explain_jira_error(exc)


def test_journal_diffs_consecutive_versions_and_marks_removed():
    from datetime import date, datetime
    from types import SimpleNamespace

    from app.routers.sheets_sync import build_journal

    def v(vf, vt, income, name="Иван"):
        return SimpleNamespace(specialist_name=name, project="НЦ", stack="QA", period=date(2026, 8, 1), dedup_seq=0,
                               valid_from=vf, valid_to=vt, bmp_revenue=income, manager_name="М")

    t1, t2, t3 = datetime(2026, 10, 1), datetime(2026, 10, 2), datetime(2026, 10, 3)
    changes = build_journal(
        [v(t1, t2, 100.0), v(t2, None, 150.0), v(t1, t3, 5.0, name="Пётр")],
        ("specialist_name", "project", "stack"), ("specialist_name", "project"), ["bmp_revenue", "manager_name"],
    )
    assert [(c["label"], c["kind"], c["field"], c["old_value"], c["new_value"]) for c in changes] == [
        ("Пётр · НЦ", "removed", None, None, None),
        ("Иван · НЦ", "changed", "bmp_revenue", "100.0", "150.0"),
    ]

"""Тесты таблиц проектов («Аутсорс»): разбор вкладки, пересчёт, слияние с защитой правок."""

from __future__ import annotations

from app.services.outsource_projects import (
    ParsedProjectRow,
    compute_row,
    compute_totals,
    discrepancies,
    is_project_tab_title,
    match_renamed_rows,
    merge_row,
    parse_project_tab,
    rub_mismatches,
)

GROUP = ["", "", "Статья расхода", "", "Ставки руб", "", "БМП", "", "", "", "", "ОП (ч)", "", "", "", "",
         "ФАКТ за период", "", "", "", "", "Прочие расходы, руб.", "Согласовано с заказчиком", ""]
LABELS = ["", "", "ФИО", "Роль", "Клиент без НДС", "Себес без НДС",
          "Доход (ч)", "Доход (руб.)", "Расход (ч)", "Расход (руб.)", "Выручка (руб.)",
          "Доход (ч)", "Доход (руб.)", "Расход (ч)", "Расход (руб.)", "Выручка (руб.)",
          "Доход (ч)", "Доход без НДС", "Расход (ч)", "Расход без НДС", "Маржа без НДС",
          "", "Доход (ч)", "Доход без НДС"]


def _data_row(label, name, role, client, cost, bmp, op, fact, other=0, agreed=(None, None)):
    def block(h_in, h_out):
        return [h_in, h_in * client, h_out, h_out * cost, h_in * client - h_out * cost]
    return [label, "", name, role, client, cost, *block(*bmp), *block(*op), *block(*fact), other, *agreed]


def _grid():
    return [
        GROUP,
        LABELS,
        _data_row("01.08-31.08", "Иван Петров", "ПМ", 1000, 500, (184, 145), (184, 145), (17, 57)),
        _data_row("", "Анна Смирнова", "QA", 1000, 500, (84, 150), (84, 150), (40, 40)),
        _data_row("", "", "", 1000, 500, (10, 10), (10, 10), (0, 0)),
        _data_row("", "", "", 1000, 500, (5, 5), (5, 5), (0, 0)),
        ["", "", "Итого:", "", "", "", 283, 283000, 310, 155000, 128000],
        [],
    ]


def test_is_project_tab_title():
    assert is_project_tab_title("Альфа Ритейл")
    assert not is_project_tab_title("PnL")
    assert not is_project_tab_title("РЕАЛ/УТИЛ")
    assert not is_project_tab_title("Шаблон (ред)")


def test_parse_returns_none_for_non_project_tab():
    assert parse_project_tab([["Дата", "Сумма"], [1, 2]]) is None


def test_parse_project_tab_rows_blocks_and_label():
    rows = parse_project_tab(_grid())
    assert len(rows) == 4  # строка «Итого:» пропущена
    first = rows[0]
    assert first.period_label == "01.08-31.08"
    assert first.person_name == "Иван Петров" and first.role == "ПМ"
    assert first.inputs["client_rate"] == 1000 and first.inputs["cost_rate"] == 500
    assert first.inputs["bmp_income_hours"] == 184 and first.inputs["bmp_expense_hours"] == 145
    assert first.inputs["fact_income_hours"] == 17 and first.inputs["fact_expense_hours"] == 57
    assert first.sheet_rub["fact_result_rub"] == -11500
    # метка месяца протягивается вниз (объединённая ячейка)
    assert {r.period_label for r in rows} == {"01.08-31.08"}


def test_parse_row_keys_unique_even_with_blank_names():
    rows = parse_project_tab(_grid())
    keys = [r.row_key for r in rows]
    assert len(set(keys)) == len(keys)  # две безымянные строки получают разные n-е дубли


def test_compute_row_matches_sheet_formulas():
    row = parse_project_tab(_grid())[0]
    computed = compute_row(row.inputs)
    assert computed["bmp_income_rub"] == 184000
    assert computed["bmp_expense_rub"] == 72500
    assert computed["bmp_result_rub"] == 111500
    assert computed["fact_result_rub"] == -11500
    assert rub_mismatches(row.inputs, row.sheet_rub) == []


def test_compute_row_missing_input_gives_none_not_zero():
    computed = compute_row({"client_rate": None, "cost_rate": 500, "bmp_income_hours": 10, "bmp_expense_hours": 4})
    assert computed["bmp_income_rub"] is None
    assert computed["bmp_expense_rub"] == 2000
    assert computed["bmp_result_rub"] is None


def test_rub_mismatch_reported_when_sheet_rubles_are_manual():
    row = parse_project_tab(_grid())[0]
    row.sheet_rub["bmp_income_rub"] = 180000  # в таблице введено руками
    mism = rub_mismatches(row.inputs, row.sheet_rub)
    assert mism and mism[0]["column"] == "bmp_income_rub"


def test_totals_sum_hours_and_computed_rubles():
    rows = parse_project_tab(_grid())
    flat = [{**r.inputs, **compute_row(r.inputs)} for r in rows]
    totals = compute_totals(flat)
    assert totals["bmp_income_hours"] == 184 + 84 + 10 + 5
    assert totals["bmp_income_rub"] == 283000


def _parsed(**inputs) -> ParsedProjectRow:
    base = {"client_rate": 1000.0, "cost_rate": 500.0, "bmp_income_hours": 10.0}
    return ParsedProjectRow(
        period_label="01.08-31.08", position=3, person_name="Иван Петров", role="ПМ",
        inputs={**base, **inputs}, sheet_rub={},
    )


def test_merge_overwrites_untouched_fields_and_records_history():
    current = {"person_name": "Иван Петров", "role": "ПМ", "client_rate": 1000.0, "cost_rate": 500.0,
               "bmp_income_hours": 10.0}
    change = merge_row(current, edited=set(), parsed=_parsed(client_rate=1200.0, bmp_income_hours=12.0))
    assert change.set_values == {"client_rate": 1200.0, "bmp_income_hours": 12.0}
    assert change.history == [("client_rate", 1000.0, 1200.0)]  # часы — не из пяти левых колонок
    assert change.protected_conflicts == []


def test_merge_protects_edited_field_and_reports_conflict():
    current = {"person_name": "Иван Петров", "role": "ПМ", "client_rate": 1500.0, "cost_rate": 500.0,
               "bmp_income_hours": 10.0}
    change = merge_row(current, edited={"client_rate"}, parsed=_parsed(client_rate=1200.0))
    assert "client_rate" not in change.set_values  # правку таблица не перезаписывает
    assert change.protected_conflicts == ["client_rate"]
    assert change.sheet_values["client_rate"] == 1200.0


def test_discrepancy_hidden_after_keep_mine_until_sheet_changes():
    current = {"client_rate": 1500.0}
    sheet = {"client_rate": 1200.0}
    assert discrepancies(current, {"client_rate"}, sheet, acked={}) == {
        "client_rate": {"mine": 1500.0, "sheet": 1200.0}
    }
    assert discrepancies(current, {"client_rate"}, sheet, acked={"client_rate": 1200.0}) == {}
    # таблица снова изменилась — расхождение возвращается
    assert discrepancies(current, {"client_rate"}, {"client_rate": 1300.0}, acked={"client_rate": 1200.0})


def test_discrepancy_absent_when_values_equal():
    assert discrepancies({"client_rate": 1200.0}, {"client_rate"}, {"client_rate": 1200.0}, acked={}) == {}


def test_rate_with_fractional_kopecks_is_not_a_change():
    # в БД — 6 знаков, в таблице — полная точность: это не изменение
    current = {"person_name": "Иван Петров", "role": "ПМ", "client_rate": 952.380952, "cost_rate": 500.0,
               "bmp_income_hours": 10.0}
    change = merge_row(current, edited=set(), parsed=_parsed(client_rate=952.3809523809524))
    assert change.set_values == {}
    assert change.history == []


def test_precision_restore_updates_value_without_history():
    # старые записи (до 015) хранили 952,38: значение уточняется, историю не засоряем
    current = {"person_name": "Иван Петров", "role": "ПМ", "client_rate": 952.38, "cost_rate": 500.0,
               "bmp_income_hours": 10.0}
    change = merge_row(current, edited=set(), parsed=_parsed(client_rate=952.3809523809524))
    assert change.set_values == {"client_rate": 952.3809523809524}
    assert change.history == []


def test_real_rate_change_still_recorded():
    current = {"person_name": "Иван Петров", "role": "ПМ", "client_rate": 952.380952, "cost_rate": 500.0,
               "bmp_income_hours": 10.0}
    change = merge_row(current, edited=set(), parsed=_parsed(client_rate=1000.0))
    assert change.history == [("client_rate", 952.380952, 1000.0)]


def _orphan(key, position, name=None, role=None, label="01.08-31.08"):
    return {"row_key": key, "period_label": label, "position": position, "person_name": name, "role": role}


def _cand(key, position, name=None, role=None, label="01.08-31.08"):
    return ParsedProjectRow(period_label=label, position=position, person_name=name, role=role,
                            inputs={}, sheet_rub={}, row_key=key)


def test_name_appeared_in_sheet_matches_same_row():
    # в таблице у строки 5 появилось ФИО: ключ сменился, но это та же строка
    pairs = match_renamed_rows([_orphan("01.08-31.08|||0", 5)], [_cand("01.08-31.08|иван петров||0", 5, "Иван Петров")])
    assert pairs == {"01.08-31.08|иван петров||0": "01.08-31.08|||0"}


def test_name_removed_from_sheet_also_matches():
    pairs = match_renamed_rows([_orphan("k-old", 7, "Иван Петров", "ПМ")], [_cand("k-new", 7, None, "ПМ")])
    assert pairs == {"k-new": "k-old"}


def test_different_person_on_same_row_is_not_matched():
    # на этой строке теперь другой человек — это не переименование, а замена
    pairs = match_renamed_rows([_orphan("k-old", 5, "Иван Петров")], [_cand("k-new", 5, "Анна Смирнова")])
    assert pairs == {}


def test_different_row_or_period_is_not_matched():
    assert match_renamed_rows([_orphan("a", 5)], [_cand("b", 6, "Иван")]) == {}
    assert match_renamed_rows([_orphan("a", 5, label="01.08-31.08")], [_cand("b", 5, "Иван", label="01.09-30.09")]) == {}


def test_matching_is_one_to_one():
    orphans = [_orphan("old1", 5)]
    cands = [_cand("new1", 5, "Иван"), _cand("new2", 5, "Анна")]
    pairs = match_renamed_rows(orphans, cands)
    assert list(pairs.values()) == ["old1"] and len(pairs) == 1


def test_parser_records_sheet_columns_and_col_letters():
    from app.services.outsource_projects import col_letter

    rows = parse_project_tab(_grid())
    cols = rows[0].cols
    assert cols["person_name"] == 2 and cols["role"] == 3 and cols["client_rate"] == 4 and cols["cost_rate"] == 5
    assert cols["fact_expense_hours"] == 18 and cols["bmp_income_hours"] == 6    # S и G, как в реальных вкладках
    assert [col_letter(i) for i in (0, 18, 25, 26, 27, 701, 702)] == ["A", "S", "Z", "AA", "AB", "ZZ", "AAA"]

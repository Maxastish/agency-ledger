"""Тесты счетов из Jira: статусы, клиент из договора, даты из changelog, дебиторка."""

from __future__ import annotations

from datetime import date, datetime

from app.services.jira_invoices import (
    aging_bucket,
    data_freshness,
    derive_client,
    extract_transitions,
    parse_invoice,
    status_group,
    summarize,
)

IDS = {"Invoice Amount (RUB)": "customfield_10112", "Sum of invoice": "customfield_10226",
       "Contract Type": "customfield_10113", "Client": "customfield_10105",
       "Document Management": "customfield_10111"}


def test_status_groups_paid_includes_done():
    assert status_group("Invoice Paid") == "paid"
    assert status_group("Done") == "paid"      # все Done проходили через Invoice Paid
    assert status_group("Waiting for Payment") == "waiting"
    assert status_group("Invoice Declined") == "declined"
    assert status_group("Что-то новое") == "other"  # неизвестный статус не прячем


def test_client_from_contract_title_and_field_priority():
    assert derive_client(None, 'Договор "БетаСофт"') == ("БетаСофт", "contract_title")
    assert derive_client(None, "Договор «НордТех» №5") == ("НордТех", "contract_title")
    assert derive_client("ТРЦ Галерея", 'Договор "БетаСофт"') == ("ТРЦ Галерея", "invoice_field")
    assert derive_client(None, "Договор без кавычек") == (None, None)  # не выдумываем клиента
    assert derive_client(None, None) == (None, None)


def _issue(**over):
    base = {
        "key": "DOC-1", "id": "100",
        "fields": {
            "summary": "Счёт 1", "status": {"name": "Waiting for Payment"},
            "parent": {"key": "DOC-9"}, "created": "2026-08-01T10:00:00.000+0300", "updated": "2026-09-01T10:00:00.000+0300",
            "customfield_10112": 120000, "customfield_10226": 120000,
            "customfield_10113": {"value": "OutStaff"}, "customfield_10105": None,
        },
        "changelog": {"histories": [
            {"created": "2026-08-20T09:00:00.000+0300",
             "items": [{"field": "status", "fromString": "Invoice Ready", "toString": "Waiting for Payment"}]},
            {"created": "2026-08-05T09:00:00.000+0300",
             "items": [{"field": "status", "fromString": "Invoicing", "toString": "Invoice Ready"}]},
            {"created": "2026-08-06T09:00:00.000+0300",
             "items": [{"field": "assignee", "fromString": "a", "toString": "b"}]},
        ]},
    }
    base["fields"].update(over)
    return base


def test_parse_invoice_dates_and_contract_client():
    inv = parse_invoice(_issue(), IDS, {"DOC-9": {"summary": 'Договор "БетаСофт"'}})
    assert inv["status_group"] == "waiting"
    assert inv["client_name"] == "БетаСофт"
    assert inv["amount_rub"] == 120000 and inv["contract_type"] == "OutStaff"
    assert inv["ready_at"] == datetime(2026, 8, 5, 9, 0)
    assert inv["waiting_since"] == datetime(2026, 8, 20, 9, 0)
    assert inv["paid_at"] is None
    # по возрастанию времени и только переходы статуса
    assert [h["to"] for h in inv["status_history"]] == ["Invoice Ready", "Waiting for Payment"]


def test_paid_date_from_changelog():
    issue = _issue(status={"name": "Done"})
    issue["changelog"]["histories"].append(
        {"created": "2026-09-10T12:00:00.000+0300",
         "items": [{"field": "status", "fromString": "Waiting for Payment", "toString": "Invoice Paid"}]}
    )
    inv = parse_invoice(issue, IDS, {})
    assert inv["status_group"] == "paid" and inv["paid_at"] == datetime(2026, 9, 10, 12, 0)


def test_amount_fallback_and_mismatch_flag():
    inv = parse_invoice(_issue(customfield_10112=None, customfield_10226=5000), IDS, {})
    assert inv["amount_rub"] == 5000 and inv["amount_mismatch"] is False  # запасное поле, не «несовпадение»
    inv = parse_invoice(_issue(customfield_10112=1000, customfield_10226=1200), IDS, {})
    assert inv["amount_mismatch"] is True


def test_extract_transitions_empty():
    assert extract_transitions(None) == []
    assert extract_transitions({"histories": []}) == []


def test_aging_buckets():
    assert aging_bucket(0) == "0-30" and aging_bucket(30) == "0-30"
    assert aging_bucket(31) == "31-60" and aging_bucket(90) == "61-90" and aging_bucket(91) == "90+"


def test_summarize_receivables_and_paid_by_month():
    invoices = [
        {"status_group": "waiting", "amount_rub": 100.0, "client_name": "БетаСофт",
         "waiting_since": datetime(2026, 10, 1), "created_jira": datetime(2026, 9, 1), "paid_at": None},
        {"status_group": "waiting", "amount_rub": 50.0, "client_name": "БетаСофт",
         "waiting_since": datetime(2026, 7, 1), "created_jira": datetime(2026, 6, 1), "paid_at": None},
        {"status_group": "waiting", "amount_rub": 10.0, "client_name": None,
         "waiting_since": None, "created_jira": datetime(2026, 10, 10), "paid_at": None},
        {"status_group": "paid", "amount_rub": 300.0, "client_name": "БетаСофт",
         "waiting_since": None, "created_jira": None, "paid_at": datetime(2026, 9, 17)},
        {"status_group": "draft", "amount_rub": 5.0, "client_name": None,
         "waiting_since": None, "created_jira": None, "paid_at": None},
    ]
    s = summarize(invoices, today=date(2026, 10, 15))
    groups = {g["group"]: g for g in s["groups"]}
    assert groups["waiting"]["count"] == 3 and groups["waiting"]["amount"] == 160.0
    assert groups["paid"]["amount"] == 300.0
    krok = next(r for r in s["receivables"] if r["client"] == "БетаСофт")
    assert krok["amount"] == 150.0 and krok["aging_0-30"] == 100.0 and krok["aging_90+"] == 50.0
    assert krok["oldest_days"] == 106
    assert any(r["client"] == "Клиент не определён" for r in s["receivables"])
    assert s["paid_by_month"] == [{"month": "2026-09", "amount": 300.0}]


def test_freshness_stale_when_no_recent_events():
    invoices = [
        {"status_group": "paid", "amount_rub": 100.0, "paid_at": datetime(2025, 10, 28), "waiting_since": None,
         "created_jira": datetime(2025, 9, 1)},
        {"status_group": "draft", "amount_rub": 40.0, "paid_at": None, "waiting_since": None,
         "created_jira": datetime(2026, 3, 1)},
        {"status_group": "ready", "amount_rub": 60.0, "paid_at": None, "waiting_since": None,
         "created_jira": datetime(2026, 8, 19)},
    ]
    f = data_freshness(invoices, today=date(2026, 10, 15))
    assert f["last_event_at"] == datetime(2025, 10, 28)
    assert f["stale"] is True and f["days_since_event"] == 352
    assert f["stuck_after_event"] == {"count": 2, "amount": 100.0}


def test_freshness_not_stale_with_recent_payment():
    invoices = [{"status_group": "paid", "amount_rub": 1.0, "paid_at": datetime(2026, 10, 1),
                 "waiting_since": None, "created_jira": datetime(2026, 9, 1)}]
    f = data_freshness(invoices, today=date(2026, 10, 15))
    assert f["stale"] is False and f["stuck_after_event"]["count"] == 0


def test_freshness_without_any_events_is_stale():
    assert data_freshness([], today=date(2026, 10, 15))["stale"] is True


def test_summary_lists_all_clients_not_only_with_receivables():
    invoices = [
        {"status_group": "paid", "amount_rub": 10.0, "client_name": "БетаСофт",
         "waiting_since": None, "created_jira": None, "paid_at": datetime(2026, 1, 1)},
        {"status_group": "waiting", "amount_rub": 5.0, "client_name": "НордТех",
         "waiting_since": datetime(2026, 1, 1), "created_jira": None, "paid_at": None},
        {"status_group": "draft", "amount_rub": 1.0, "client_name": None,
         "waiting_since": None, "created_jira": None, "paid_at": None},
    ]
    s = summarize(invoices, today=date(2026, 10, 15))
    assert s["clients"] == ["НордТех", "БетаСофт"] or s["clients"] == sorted(["БетаСофт", "НордТех"])
    assert len(s["receivables"]) == 1  # дебиторка — только НордТех

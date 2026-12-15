"""API: счета из Jira (сводка, фильтры, права) и настройки автосинхронизации по модулям."""

from __future__ import annotations

from datetime import datetime


def _seed_invoices(sync_engine):
    from sqlalchemy.orm import Session

    from app.models import JiraInvoice

    def inv(key, group, status, amount, client, **dates):
        return JiraInvoice(
            issue_key=key, issue_id=key.split("-")[1], summary=f"Счёт {key}", status=status, status_group=group,
            amount_rub=amount, client_name=client, client_source="contract_title" if client else None,
            created_jira=dates.get("created"), waiting_since=dates.get("waiting"), paid_at=dates.get("paid"),
            status_history=[], amount_mismatch=False,
        )

    with Session(sync_engine) as s:
        s.add_all([
            inv("DOC-1", "waiting", "Waiting for Payment", 100000, "БетаСофт",
                created=datetime(2025, 8, 1), waiting=datetime(2025, 8, 10)),
            inv("DOC-2", "waiting", "Waiting for Payment", 50000, None, created=datetime(2025, 9, 1)),
            inv("DOC-3", "paid", "Done", 300000, "БетаСофт", created=datetime(2025, 5, 1), paid=datetime(2025, 10, 28)),
            inv("DOC-4", "paid", "Invoice Paid", 70000, "НордТех", created=datetime(2025, 4, 1), paid=datetime(2025, 6, 1)),
            inv("DOC-5", "draft", "Invoicing", 10000, "НордТех", created=datetime(2026, 8, 19)),
        ])
        s.commit()


def test_invoices_summary_receivables_clients_and_freshness(app_client, accountant_headers, sync_engine):
    _seed_invoices(sync_engine)
    s = app_client.get("/api/invoices/summary", headers=accountant_headers).json()

    groups = {g["group"]: g for g in s["groups"]}
    assert groups["waiting"]["count"] == 2 and groups["waiting"]["amount"] == 150000
    assert groups["paid"]["count"] == 2 and groups["paid"]["amount"] == 370000

    by_client = {r["client"]: r for r in s["receivables"]}
    assert by_client["БетаСофт"]["amount"] == 100000
    assert "Клиент не определён" in by_client                        # клиента не выдумываем
    assert s["clients"] == ["БетаСофт", "НордТех"] or set(s["clients"]) == {"БетаСофт", "НордТех"}   # все клиенты

    fresh = s["freshness"]
    assert fresh["stale"] is True                                   # последнее движение — 28.10.2025
    assert fresh["stuck_after_event"]["count"] == 1                 # DOC-5 создан позже и не сдвинулся


def test_invoice_list_filters(app_client, accountant_headers, sync_engine):
    _seed_invoices(sync_engine)
    waiting = app_client.get("/api/invoices/?status_group=waiting", headers=accountant_headers).json()
    assert {i["issue_key"] for i in waiting} == {"DOC-1", "DOC-2"}
    assert all(i["days_waiting"] is not None for i in waiting)

    krok = app_client.get("/api/invoices/?client=БетаСофт", headers=accountant_headers).json()
    assert {i["issue_key"] for i in krok} == {"DOC-1", "DOC-3"}

    none = app_client.get("/api/invoices/?client=__none__", headers=accountant_headers).json()
    assert [i["issue_key"] for i in none] == ["DOC-2"]

    search = app_client.get("/api/invoices/?q=DOC-4", headers=accountant_headers).json()
    assert [i["issue_key"] for i in search] == ["DOC-4"]


def test_invoice_sync_requires_admin_and_token(app_client, admin_headers):
    # токена Jira в тестовом окружении нет -> понятный отказ, а не падение
    resp = app_client.post("/api/invoices/sync", json={"full": False}, headers=admin_headers)
    assert resp.status_code == 503


def test_sync_settings_default_off_and_admin_toggle(app_client, admin_headers, accountant_headers):
    listing = app_client.get("/api/sync-settings/", headers=accountant_headers).json()
    modules = {m["module"]: m for m in listing}
    assert set(modules) == {"jira_hours", "outstaff", "outsource", "company_pnl", "invoices", "jira_developers"}
    assert all(m["auto_enabled"] is False for m in modules.values())     # по умолчанию выключено

    on = app_client.put("/api/sync-settings/outsource", json={"auto_enabled": True}, headers=admin_headers)
    assert on.status_code == 200 and on.json()["auto_enabled"] is True
    again = {m["module"]: m for m in app_client.get("/api/sync-settings/", headers=accountant_headers).json()}
    assert again["outsource"]["auto_enabled"] is True and again["jira_hours"]["auto_enabled"] is False

    assert app_client.put("/api/sync-settings/nope", json={"auto_enabled": True}, headers=admin_headers).status_code == 404

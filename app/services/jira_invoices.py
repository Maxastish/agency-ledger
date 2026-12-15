"""Счета из Jira (дебиторка): задачи типа Invoice проекта DOC.

Что известно (разведка 15.10.2026, #23/#24):
- сумма — «Invoice Amount (RUB)» (87%; «Sum of invoice» — запасная, у 9 счетов
  расходятся — помечаем `amount_mismatch`);
- статусы: To Do → Invoicing → Invoice Ready → Waiting for Payment → Invoice Paid →
  Done (все Done проходили через Invoice Paid), отдельно Invoice Declined;
- даты событий — только в истории статусов (поля «дата оплаты» нет);
- клиент: поле Client у счёта заполнено у единиц; надёжнее название договора-
  родителя вида `Договор "БетаСофт"` (81%) — берём его, поле Client приоритетнее.

Чистая логика (группы статусов, клиент, переходы, агрегаты) — без БД и сети.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime

from loguru import logger
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import JiraInvoice

STATUS_GROUPS = {
    "to do": "draft",
    "clarification": "draft",
    "invoicing": "draft",
    "invoice ready": "ready",
    "waiting for payment": "waiting",
    "invoice paid": "paid",
    "done": "paid",
    "invoice declined": "declined",
}
GROUP_LABELS = {
    "draft": "В подготовке",
    "ready": "Готов к отправке",
    "waiting": "Ожидает оплаты",
    "paid": "Оплачен",
    "declined": "Отклонён",
    "other": "Прочее",
}
GROUP_ORDER = ["waiting", "ready", "draft", "paid", "declined", "other"]

AGING_BUCKETS = (("0-30", 0, 30), ("31-60", 31, 60), ("61-90", 61, 90), ("90+", 91, None))

_QUOTED = re.compile(r'"([^"]+)"|«([^»]+)»|“([^”]+)”')
_FIELD_NAMES = {
    "amount": "Invoice Amount (RUB)",
    "sum": "Sum of invoice",
    "contract_type": "Contract Type",
    "client": "Client",
    "doc_mgmt": "Document Management",
}
# запасные id, если по имени поле не нашлось (из разведки)
_FALLBACK_IDS = {
    "amount": "customfield_10112",
    "sum": "customfield_10226",
    "contract_type": "customfield_10113",
    "client": "customfield_10105",
    "doc_mgmt": "customfield_10111",
}


def status_group(status: str | None) -> str:
    return STATUS_GROUPS.get((status or "").strip().lower(), "other")


def _clean(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, dict):  # select-поле Jira: {"value": "OutStaff"}
        value = value.get("value") or value.get("name")
    if isinstance(value, list):
        value = ", ".join(str(_clean(v)) for v in value if _clean(v))
    text = re.sub(r"\s+", " ", str(value)).strip() if value is not None else ""
    return text or None


def derive_client(invoice_client, contract_summary: str | None) -> tuple[str | None, str | None]:
    """(имя клиента, источник). Поле Client у счёта приоритетнее; иначе название в
    кавычках из заголовка договора. Не нашли — None: клиента не выдумываем."""
    direct = _clean(invoice_client)
    if direct:
        return direct, "invoice_field"
    if contract_summary:
        m = _QUOTED.search(contract_summary)
        if m:
            name = _clean(next(g for g in m.groups() if g))
            if name:
                return name, "contract_title"
    return None, None


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        # Jira: 2026-10-01T12:34:56.789+0300 — берём как местное время без зоны
        return datetime.fromisoformat(value[:19])
    except ValueError:
        return None


def extract_transitions(changelog: dict | None) -> list[dict]:
    """Переходы статуса из changelog, по возрастанию времени: {at, from, to}."""
    result = []
    for history in (changelog or {}).get("histories", []):
        for item in history.get("items", []):
            if item.get("field") == "status":
                at = _parse_dt(history.get("created"))
                if at:
                    result.append({"at": at, "from": item.get("fromString"), "to": item.get("toString")})
    return sorted(result, key=lambda t: t["at"])


def last_entered(transitions: list[dict], *statuses: str) -> datetime | None:
    wanted = {s.lower() for s in statuses}
    hits = [t["at"] for t in transitions if (t["to"] or "").lower() in wanted]
    return hits[-1] if hits else None


def to_number(value) -> float | None:
    if value is None or value == "":
        return None
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return None


def parse_invoice(issue: dict, field_ids: dict[str, str], contracts: dict[str, dict]) -> dict:
    """Задача Jira (с changelog) -> значения строки jira_invoices."""
    f = issue.get("fields", {})
    ids = {k: field_ids.get(_FIELD_NAMES[k]) or _FALLBACK_IDS[k] for k in _FIELD_NAMES}
    amount = to_number(f.get(ids["amount"]))
    total = to_number(f.get(ids["sum"]))
    status = (f.get("status") or {}).get("name") or ""
    transitions = extract_transitions(issue.get("changelog"))

    parent = f.get("parent") or {}
    contract_key = parent.get("key")
    contract = contracts.get(contract_key, {}) if contract_key else {}
    contract_summary = contract.get("summary") or (parent.get("fields") or {}).get("summary")
    client, source = derive_client(f.get(ids["client"]), contract_summary)

    group = status_group(status)
    if amount is None:
        amount = total
    return {
        "issue_key": issue["key"],
        "issue_id": str(issue.get("id", "")),
        "summary": f.get("summary") or "",
        "status": status,
        "status_group": group,
        "amount_rub": amount,
        "sum_of_invoice": total,
        "amount_mismatch": amount is not None and total is not None and abs(amount - total) > 0.01,
        "contract_type": _clean(f.get(ids["contract_type"])),
        "client_name": client,
        "client_source": source,
        "contract_key": contract_key,
        "contract_summary": contract_summary,
        "document_management": _clean(f.get(ids["doc_mgmt"])),
        "created_jira": _parse_dt(f.get("created")),
        "updated_jira": _parse_dt(f.get("updated")),
        "ready_at": last_entered(transitions, "Invoice Ready"),
        "waiting_since": last_entered(transitions, "Waiting for Payment"),
        "paid_at": last_entered(transitions, "Invoice Paid") or (
            last_entered(transitions, "Done") if group == "paid" else None
        ),
        "declined_at": last_entered(transitions, "Invoice Declined"),
        "status_history": [
            {"at": t["at"].isoformat(), "from": t["from"], "to": t["to"]} for t in transitions
        ],
    }


# ── агрегаты для страницы ──────────────────────────────────────────────────

def aging_bucket(days: int) -> str:
    for name, low, high in AGING_BUCKETS:
        if days >= low and (high is None or days <= high):
            return name
    return AGING_BUCKETS[0][0]


def summarize(invoices: list[dict], today: date | None = None) -> dict:
    """Сводка: по группам статусов, дебиторка по клиентам со старением, оплаты по месяцам.
    Дебиторка = «Ожидает оплаты»; возраст — со дня перехода в этот статус
    (нет в истории — со дня создания)."""
    today = today or date.today()
    groups: dict[str, dict] = {g: {"group": g, "label": GROUP_LABELS[g], "count": 0, "amount": 0.0} for g in GROUP_ORDER}
    receivables: dict[str, dict] = {}
    paid_by_month: dict[str, float] = defaultdict(float)

    for inv in invoices:
        g = inv["status_group"] if inv["status_group"] in groups else "other"
        amount = float(inv["amount_rub"] or 0)
        groups[g]["count"] += 1
        groups[g]["amount"] += amount
        if g == "waiting":
            client = inv.get("client_name") or "Клиент не определён"
            since = inv.get("waiting_since") or inv.get("created_jira")
            days = (today - since.date()).days if since else 0
            row = receivables.setdefault(
                client,
                {"client": client, "count": 0, "amount": 0.0, "oldest_days": 0,
                 **{f"aging_{b[0]}": 0.0 for b in AGING_BUCKETS}},
            )
            row["count"] += 1
            row["amount"] += amount
            row["oldest_days"] = max(row["oldest_days"], days)
            row[f"aging_{aging_bucket(max(days, 0))}"] += amount
        if g == "paid" and inv.get("paid_at"):
            paid_by_month[inv["paid_at"].strftime("%Y-%m")] += amount

    return {
        # все клиенты, у которых есть счета (для фильтра), а не только с дебиторкой
        "clients": sorted({inv["client_name"] for inv in invoices if inv.get("client_name")}),
        "groups": [{**v, "amount": round(v["amount"], 2)} for v in groups.values()],
        "receivables": sorted(
            ({**r, "amount": round(r["amount"], 2),
              **{k: round(v, 2) for k, v in r.items() if k.startswith("aging_")}} for r in receivables.values()),
            key=lambda r: -r["amount"],
        ),
        "paid_by_month": [{"month": m, "amount": round(a, 2)} for m, a in sorted(paid_by_month.items())],
    }


STALE_AFTER_DAYS = 60


def data_freshness(invoices: list[dict], today: date | None = None) -> dict:
    """Насколько статусы счетов актуальны: когда в последний раз кто-то двигал счёт в
    «Ожидает оплаты»/«Оплачен». Если давно — дебиторка из Jira недостоверна, а счета,
    созданные после этого события и не сдвинувшиеся с места, — вероятно, не ведутся."""
    today = today or date.today()
    events = [
        d for inv in invoices for d in (inv.get("paid_at"), inv.get("waiting_since")) if d is not None
    ]
    last_event = max(events) if events else None
    after = [
        inv
        for inv in invoices
        if last_event
        and inv.get("created_jira")
        and inv["created_jira"] > last_event
        and inv.get("status_group") in ("draft", "ready")
    ]
    days = (today - last_event.date()).days if last_event else None
    return {
        "last_event_at": last_event,
        "days_since_event": days,
        "stale": last_event is None or (days is not None and days > STALE_AFTER_DAYS),
        "stuck_after_event": {
            "count": len(after),
            "amount": round(sum(float(i.get("amount_rub") or 0) for i in after), 2),
        },
    }


# ── синхронизация ──────────────────────────────────────────────────────────

_INVOICE_FIELDS = ["summary", "status", "parent", "created", "updated"]


async def sync_invoices(full: bool = False) -> dict:
    """Счета из Jira. Первый запуск (пустая таблица) и full=True — все счета;
    иначе — изменённые за последние 3 дня. Договоры-родители подтягиваются пачками."""
    from app.config import get_settings
    from app.db.database import AsyncSessionLocal
    from app.services.jira_client import JiraClient

    settings = get_settings()
    if not settings.jira_api_token:
        return {"skipped": True}
    client = JiraClient(settings.jira_base_url, settings.jira_email, settings.jira_api_token)
    try:
        field_ids = await client.get_custom_field_ids()
        wanted = [field_ids.get(n) or _FALLBACK_IDS[k] for k, n in _FIELD_NAMES.items()]
        async with AsyncSessionLocal() as db:
            existing = (await db.execute(select(func.count()).select_from(JiraInvoice))).scalar_one()
        everything = full or existing == 0
        jql = "issuetype = Invoice" if everything else "issuetype = Invoice AND updated >= -3d"
        issues = await client.search_issues(jql + " ORDER BY created ASC", _INVOICE_FIELDS + wanted, expand="changelog")

        contract_keys = sorted({i["fields"]["parent"]["key"] for i in issues if (i["fields"].get("parent") or {}).get("key")})
        contracts: dict[str, dict] = {}
        for start in range(0, len(contract_keys), 50):
            chunk = contract_keys[start : start + 50]
            found = await client.search_issues(f"key in ({','.join(chunk)})", ["summary"])
            for c in found:
                contracts[c["key"]] = {"summary": (c.get("fields") or {}).get("summary")}
    finally:
        await client.aclose()

    now = datetime.utcnow()
    stats = {"fetched": len(issues), "inserted": 0, "updated": 0, "mode": "full" if everything else "incremental"}
    async with AsyncSessionLocal() as db:
        existing_rows = {
            r.issue_key: r
            for r in (await db.execute(select(JiraInvoice).where(JiraInvoice.issue_key.in_([i["key"] for i in issues])))).scalars()
        } if issues else {}
        for issue in issues:
            values = parse_invoice(issue, field_ids, contracts)
            row = existing_rows.get(values["issue_key"])
            if row is None:
                db.add(JiraInvoice(**values, synced_at=now, first_seen_at=now))
                stats["inserted"] += 1
            else:
                for k, v in values.items():
                    setattr(row, k, v)
                row.synced_at = now
                stats["updated"] += 1
        await db.commit()
    logger.info("jira_invoices: {}", stats)
    return stats

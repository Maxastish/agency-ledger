"""Разработчики и ставки из Jira (#38): задачи типа Developer.

Это источник правды по людям и ставкам закупки (таблицы бухгалтера у нас — образцы
формата). Что известно по разведке 15.10.2026:

- «Cost By Contract» — ставка закупки (заполнена у ~75%), значения 1600–3000, медиана 2500
  — по распределению это ₽/час; единицы в Jira явно не указаны (поле `Currency` — RUB);
- проект — ссылка типа «Parent» на задачу типа Project (у ~61%), название клиента/проекта —
  в её summary; период работы — Resource Period (начало/конец);
- один человек может быть в нескольких задачах Developer (разные проекты).

Чистая логика (разбор, подбор разработчика под строку проекта) — без сети и БД.
"""

from __future__ import annotations

import re
from datetime import date, datetime

from loguru import logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import JiraDeveloper, JiraStaff

# запасные id, если по имени поле не нашлось (из разведки)
_FALLBACK_IDS = {
    "fio": "customfield_10230",
    "email": "customfield_10232",
    "role": "customfield_10239",
    "cost": "customfield_10249",
    "currency": "customfield_10229",
    "period_start": "customfield_10100",
    "period_end": "customfield_10101",
}
_EXACT_NAMES = {
    "fio": "Developer FIO",
    "email": "Developer Email",
    "role": "Developer Role",
    "cost": "Cost By Contract",
    "currency": "Currency",
}

ACTIVE_STATUSES = {"in progress", "todo", "to do", "k выполнению", "к выполнению"}


def resolve_field_ids(custom_fields: dict[str, str]) -> dict[str, str]:
    """Имя поля -> id: точные имена, период ищется по подстроке «resource period»."""
    ids = {}
    for key, name in _EXACT_NAMES.items():
        ids[key] = custom_fields.get(name) or _FALLBACK_IDS[key]
    lowered = {n.lower(): i for n, i in custom_fields.items()}
    for key, marker in (("period_start", "start"), ("period_end", "end")):
        found = next(
            (i for n, i in lowered.items() if "resource period" in n and marker in n),
            None,
        )
        ids[key] = found or _FALLBACK_IDS[key]
    return ids


def _text(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, dict):
        value = value.get("value") or value.get("name") or value.get("displayName")
    text = re.sub(r"\s+", " ", str(value)).strip() if value is not None else ""
    return text or None


def _number(value) -> float | None:
    try:
        return None if value in (None, "") else round(float(value), 2)
    except (TypeError, ValueError):
        return None


def _date(value) -> date | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value)[:10]).date()
    except ValueError:
        return None


def _dt(value) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value)[:19])
    except ValueError:
        return None


def status_group(status: str | None) -> str:
    return "active" if (status or "").strip().lower() in ACTIVE_STATUSES else "done"


def project_from_links(issuelinks: list[dict] | None) -> tuple[str | None, str | None]:
    """(ключ, название) связанной задачи типа Project — по ссылке «Parent»."""
    for link in issuelinks or []:
        other = link.get("inwardIssue") or link.get("outwardIssue")
        if not other:
            continue
        fields = other.get("fields") or {}
        if (fields.get("issuetype") or {}).get("name") == "Project":
            return other.get("key"), _text(fields.get("summary"))
    return None, None


def parse_developer(issue: dict, ids: dict[str, str]) -> dict:
    f = issue.get("fields", {})
    status = (f.get("status") or {}).get("name") or ""
    project_key, project_name = project_from_links(f.get("issuelinks"))
    assignee = f.get("assignee") or {}
    return {
        "issue_key": issue["key"],
        "status": status,
        "status_group": status_group(status),
        "full_name": _text(f.get(ids["fio"])) or _text(f.get("summary")) or issue["key"],
        "email": (_text(f.get(ids["email"])) or "").lower() or None,
        "role": _text(f.get(ids["role"])),
        "cost_by_contract": _number(f.get(ids["cost"])),
        "currency": _text(f.get(ids["currency"])),
        "period_start": _date(f.get(ids["period_start"])),
        "period_end": _date(f.get(ids["period_end"])),
        "project_key": project_key,
        "project_name": project_name,
        "assignee_name": _text(assignee.get("displayName")),
        "created_jira": _dt(f.get("created")),
        "updated_jira": _dt(f.get("updated")),
    }


# ── штат: карточки «Сотрудник» (проект STAFF) ──────────────────────────────

_STAFF_NAMES = {
    "fio": "ФИО",
    "position": "Должность",
    "department": "Отдел",
    "contract_format": "Формат договорных отношений",
    "rate": "Ставка rate/gross",
    "payment_date": "Дата расчёта",
    "manager": "ФИО Руководителя",
    "email": "Email",
}
WORKING_STATUSES = {"работает", "в процессе адаптации"}
# ставка в Jira — текст без единиц; по величине: до 10 000 — почасовая, больше — месячная
HOURLY_MAX = 10_000


def resolve_staff_field_ids(custom_fields: dict[str, str]) -> dict[str, str]:
    return {key: custom_fields[name] for key, name in _STAFF_NAMES.items() if name in custom_fields}


def parse_rate(raw) -> tuple[float | None, str | None]:
    """«100\u00a0000» -> (100000.0, "month"); «1 500» -> (1500.0, "hour"); не число -> (None, None)."""
    text = _text(raw)
    if not text:
        return None, None
    cleaned = re.sub(r"[\s\u00a0]", "", text).replace(",", ".")
    try:
        amount = round(float(cleaned), 2)
    except ValueError:
        return None, None
    if amount <= 0:
        return None, None
    return amount, "hour" if amount < HOURLY_MAX else "month"


def parse_staff(issue: dict, ids: dict[str, str]) -> dict:
    f = issue.get("fields", {})

    def field(key):
        return f.get(ids[key]) if key in ids else None

    status = (f.get("status") or {}).get("name") or ""
    amount, unit = parse_rate(field("rate"))
    return {
        "issue_key": issue["key"],
        "status": status,
        "status_group": "working" if status.strip().lower() in WORKING_STATUSES else "dismissed",
        "full_name": _text(field("fio")) or _text(f.get("summary")) or issue["key"],
        "email": (_text(field("email")) or "").lower() or None,
        "position": _text(field("position")),
        "department": _text(field("department")),
        "contract_format": _text(field("contract_format")),
        "rate_raw": _text(field("rate")),
        "rate_amount": amount,
        "rate_unit": unit,
        "payment_date": _text(field("payment_date")),
        "manager_name": _text(field("manager")),
        "created_jira": _dt(f.get("created")),
        "updated_jira": _dt(f.get("updated")),
    }


# ── подбор разработчика под строку таблицы проекта ───────────────────────────

def _tokens(value: str | None) -> frozenset[str]:
    cleaned = re.sub(r"[^а-яa-z0-9 ]", " ", (value or "").lower().replace("ё", "е"))
    return frozenset(t for t in cleaned.split() if t)


_TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh", "з": "z", "и": "i",
    "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t",
    "у": "u", "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "", "ы": "y",
    "ь": "", "э": "e", "ю": "yu", "я": "ya",
}
_FUZZY_RATIO = 0.85


def _canon(token: str) -> str:
    """Токен имени в латинице и «каноническом» виде: русское и английское написание одного имени
    («Дубровский» / «dubrovskiy», «Алексей» / «Alex») сходятся."""
    latin = "".join(_TRANSLIT.get(ch, ch) for ch in token.lower())
    for src, dst in (("x", "ks"), ("kh", "h"), ("sch", "sh"), ("zh", "j"), ("y", "i"), ("w", "v"), ("ts", "c"), ("ch", "c")):
        latin = latin.replace(src, dst)
    latin = re.sub(r"(.)\1+", r"\1", latin)  # двойные буквы (Anna / Ana)
    return "e" + latin[2:] if latin.startswith("ie") else latin  # Елена: Yelena / Elena


def name_tokens(name: str | None, email: str | None = None) -> list[str]:
    """Канонические токены ФИО и части email до «@» (обе записи одного человека: «Oleg Sokolov»,
    oleg.sokolov@…); инициалы и однобуквенные токены не берём."""
    local = (email or "").split("@")[0] if "@" in (email or "") else ""
    raw = re.findall(r"[а-яёa-z]+", f"{name or ''} {local}".lower())
    seen: dict[str, None] = {}
    for token in raw:
        if len(token) >= 2:
            seen.setdefault(_canon(token), None)
    return list(seen)


def _tokens_match(small: list[str], big: list[str]) -> bool:
    """Каждый токен меньшего набора находит себе свой токен в большем (точно, затем нечётко)."""
    from difflib import SequenceMatcher

    free = list(big)
    pending = []
    for token in small:
        if token in free:
            free.remove(token)
        else:
            pending.append(token)
    for token in pending:
        # нечёткое совпадение — только при той же первой букве: «Тарасов» и «Карасов» — разные фамилии,
        # одна буква в начале решает (транслитерация первую букву не меняет)
        candidates = [t for t in free if t[:1] == token[:1]]
        best = max(candidates, key=lambda t: SequenceMatcher(None, token, t).ratio(), default=None)
        if best is None or SequenceMatcher(None, token, best).ratio() < _FUZZY_RATIO:
            return False
        free.remove(best)
    return True


def same_person(person_name: str | None, person_email: str | None, card: dict) -> bool:
    """Карточка Jira относится к этому человеку: email, часть email до «@» (домены у одного
    человека бывают .io / .dev) или ФИО/имя из email: токены меньшего набора (≥2) находят пару в
    большем с учётом транслитерации и нечёткого написания («Oleg Sokolov» ↔ «Соколов Олег Евгеньевич»,
    «Морозова Татьяна Павловна» ↔ «Татьяна Морозова»)."""
    email = (person_email or "").strip().lower()
    local = email.split("@")[0] if "@" in email else ""
    card_email = card.get("email") or ""
    if email and card_email == email:
        return True
    if local and "@" in card_email and card_email.split("@")[0] == local:
        return True
    # ФИО одной стороны целиком находит пару среди токенов другой (ФИО + её email): так «Anastasia
    # Morozova» с чужой фамилией в почте не теряет карточку «Морозова Анастасия Сергеевна»
    mine_name, theirs_name = name_tokens(person_name), name_tokens(card.get("full_name"))
    mine_all, theirs_all = name_tokens(person_name, email), name_tokens(card.get("full_name"), card_email)
    return (len(mine_name) >= 2 and _tokens_match(mine_name, theirs_all)) or (
        len(theirs_name) >= 2 and _tokens_match(theirs_name, mine_all)
    ) or (len(mine_name) < 2 and len(mine_all) >= 2 and len(theirs_name) >= 2 and _tokens_match(mine_all, theirs_all))


def best_for_project(cards: list[dict], tab_title: str | None) -> dict | None:
    """Из карточек со ставкой — подходящая проекту вкладки (название проекта похоже на вкладку),
    затем активная, затем обновлённая позже."""
    cards = [c for c in cards if c.get("cost_by_contract") is not None]
    if not cards:
        return None
    tab_tokens = _tokens(tab_title)

    def score(d: dict):
        project_match = bool(tab_tokens and tab_tokens & _tokens(d.get("project_name")))
        return (
            project_match,
            d.get("status_group") == "active",
            d.get("updated_jira") or datetime.min,
        )

    return max(cards, key=score)


def match_developer(
    person_name: str | None,
    person_email: str | None,
    tab_title: str | None,
    developers: list[dict],
) -> dict | None:
    """Карточка Jira со ставкой для строки проекта (`same_person`). У человека может быть несколько
    карточек — по одной на проект: берём ту, чей проект похож на вкладку, затем активную, затем
    обновлённую позже. Не нашли — None: ставку не выдумываем."""
    return best_for_project(
        [d for d in developers if same_person(person_name, person_email, d)], tab_title
    )


def employee_developer_keys(employee: dict | None) -> list[str]:
    """Ключи карточек Developer, привязанных к сотруднику (список; старое одиночное поле — как запасное)."""
    if not employee:
        return []
    keys = employee.get("jira_developer_keys") or ([employee["jira_developer_key"]] if employee.get("jira_developer_key") else [])
    return [k for k in keys if k]


def resolve_developer(
    person_name: str | None,
    employee: dict | None,
    tab_title: str | None,
    developers: list[dict],
) -> dict | None:
    """Источник ставки для строки проекта: среди привязанных к сотруднику карточек Developer —
    подходящая проекту вкладки (человек может работать на нескольких проектах, у каждого своя ставка),
    затем привязанная почасовая карточка штата, иначе подбор по email/ФИО. Привязка (авто или ручная)
    приоритетнее догадок."""
    if employee:
        by_key = {d["issue_key"]: d for d in developers}
        linked = best_for_project([by_key[k] for k in employee_developer_keys(employee) if k in by_key], tab_title)
        if linked is not None:
            return linked
        card = by_key.get(employee.get("jira_staff_key")) if employee.get("jira_staff_key") else None
        if card is not None and card.get("cost_by_contract") is not None:
            return card
    return match_developer(person_name, (employee or {}).get("email"), tab_title, developers)


# ── синхронизация ──────────────────────────────────────────────────────────

async def sync_developers() -> dict:
    """Все задачи Developer (≈300) и «Сотрудник» (≈100) из Jira целиком: объём мал,
    история статусов не нужна. Результат — счётчики по разработчикам и `staff` по штату."""
    from app.config import get_settings
    from app.db.database import AsyncSessionLocal
    from app.services.jira_client import JiraClient

    settings = get_settings()
    if not settings.jira_api_token:
        return {"skipped": True}
    client = JiraClient(settings.jira_base_url, settings.jira_email, settings.jira_api_token)
    try:
        custom_fields = await client.get_custom_field_ids()
        ids = resolve_field_ids(custom_fields)
        fields = ["summary", "status", "assignee", "issuelinks", "created", "updated"] + [
            v for v in ids.values()
        ]
        issues = await client.search_issues("issuetype = Developer ORDER BY created ASC", fields)
        staff_ids = resolve_staff_field_ids(custom_fields)
        staff_issues = await client.search_issues(
            "issuetype = Сотрудник ORDER BY created ASC",
            ["summary", "status", "created", "updated"] + list(staff_ids.values()),
        )
    finally:
        await client.aclose()

    now = datetime.utcnow()
    stats = {"fetched": len(issues), "inserted": 0, "updated": 0, "with_rate": 0}
    staff_stats = {"fetched": len(staff_issues), "inserted": 0, "updated": 0, "with_rate": 0}
    async with AsyncSessionLocal() as db:
        _upsert(
            db, {r.issue_key: r for r in (await db.execute(select(JiraDeveloper))).scalars().all()},
            [parse_developer(i, ids) for i in issues], JiraDeveloper, "cost_by_contract", stats, now,
        )
        _upsert(
            db, {r.issue_key: r for r in (await db.execute(select(JiraStaff))).scalars().all()},
            [parse_staff(i, staff_ids) for i in staff_issues], JiraStaff, "rate_amount", staff_stats, now,
        )
        await db.commit()
        from app.services.employee_jira_link import auto_link_employees

        stats["employees_linked"] = await auto_link_employees(db)
    stats["staff"] = staff_stats
    logger.info("jira_developers: {}", stats)
    return stats


def _upsert(db, existing: dict, parsed: list[dict], model, rate_field: str, stats: dict, now) -> None:
    for values in parsed:
        if values[rate_field] is not None:
            stats["with_rate"] += 1
        row = existing.get(values["issue_key"])
        if row is None:
            db.add(model(**values, synced_at=now))
            stats["inserted"] += 1
        else:
            for k, v in values.items():
                setattr(row, k, v)
            row.synced_at = now
            stats["updated"] += 1


async def load_developers(db: AsyncSession) -> list[dict]:
    """Источники ставки закупки для подсказки «Себес»: карточки Developer и почасовые
    ставки штата (месячные не пересчитываем в часы — норму часов Jira не знает)."""
    rows = (await db.execute(select(JiraDeveloper))).scalars().all()
    result = [
        {
            "issue_key": r.issue_key,
            "full_name": r.full_name,
            "email": r.email,
            "role": r.role,
            "cost_by_contract": float(r.cost_by_contract) if r.cost_by_contract is not None else None,
            "currency": r.currency,
            "project_name": r.project_name,
            "status_group": r.status_group,
            "updated_jira": r.updated_jira,
        }
        for r in rows
    ]
    staff = (
        await db.execute(select(JiraStaff).where(JiraStaff.rate_unit == "hour", JiraStaff.rate_amount.is_not(None)))
    ).scalars().all()
    result += [
        {
            "issue_key": r.issue_key,
            "full_name": r.full_name,
            "email": r.email,
            "role": r.position,
            "cost_by_contract": float(r.rate_amount),
            "currency": "RUB",
            "project_name": None,
            "status_group": "active" if r.status_group == "working" else "done",
            "updated_jira": r.updated_jira,
        }
        for r in staff
    ]
    return result


async def load_monthly_staff_rates(db: AsyncSession) -> dict[str, dict]:
    """Месячные ставки из карточек «Сотрудник»: {ключ карточки: {amount, unit}}. В «Себес» (₽/ч) они не
    подставляются — норма часов Jira неизвестна, — но показываются рядом, чтобы связь с Jira была видна."""
    rows = (
        await db.execute(select(JiraStaff).where(JiraStaff.rate_unit == "month", JiraStaff.rate_amount.is_not(None)))
    ).scalars().all()
    return {r.issue_key: {"issue_key": r.issue_key, "amount": float(r.rate_amount), "unit": "month"} for r in rows}

"""Таблицы проектов («Аутсорс»): вкладка клиента из «Бюджета Аутсорса» у нас.

Вкладка клиента — построчно ФИО/роль, ставка клиента, себес и три блока БМП/ОП/ФАКТ
(часы, доход, расход, результат). Здесь она зеркалится в БД **с возможностью правки**:

- вход (то, что вводит человек): ставки, часы, прочие расходы, «согласовано» — хранится;
- расчётное (доход = часы × ставка клиента, расход = часы × себес, результат) —
  пересчитывается у нас при правке, как формулы в таблице; сравнение с цифрами
  таблицы даёт предупреждение, а не молчаливую подмену;
- правка защищена при синхронизации: значение, изменённое у нас, таблицей не
  перезаписывается, расхождение показывается и принимается кнопкой;
- история пяти левых колонок (месяц-метка, ФИО, роль, ставка клиента, себес).

Чистая логика (разбор, пересчёт, слияние) — без БД, чтобы тестироваться отдельно.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime

from loguru import logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import OutsourceProjectRow, OutsourceProjectRowHistory
from app.services.sheets_client import _parse_number

BLOCKS = ("bmp", "op", "fact")

# Числовые входы строки: то, что вводит человек / берётся из таблицы как есть.
INPUT_FIELDS = (
    "client_rate",
    "cost_rate",
    "bmp_income_hours",
    "bmp_expense_hours",
    "op_income_hours",
    "op_expense_hours",
    "fact_income_hours",
    "fact_expense_hours",
    "other_expenses",
    "agreed_income_hours",
    "agreed_income_rub",
)
TEXT_FIELDS = ("person_name", "role")
EDITABLE_FIELDS = INPUT_FIELDS + TEXT_FIELDS
# Левые «пять полей» (месяц — метка блока, не поле строки): по ним ведётся история.
HISTORY_FIELDS = ("person_name", "role", "client_rate", "cost_rate")
JIRA_KEY_PREFIX = "jira:"  # ключ строк, созданных из Jira, а не из таблицы

_TOLERANCE = 0.01  # рубли: расхождение меньше копейки не считаем

SKIP_TAB_PATTERNS = ("шаблон",)
SKIP_TAB_TITLES = {"реал/утил", "pnl", "исх.", "планерка"}


def norm(value: str | None) -> str:
    return re.sub(r"\s+", " ", (value or "").replace("\xa0", " ")).strip().lower()


def is_project_tab_title(title: str) -> bool:
    t = norm(title)
    return t not in SKIP_TAB_TITLES and not any(p in t for p in SKIP_TAB_PATTERNS)


# ── разбор листа ───────────────────────────────────────────────────────────

@dataclass
class ParsedProjectRow:
    period_label: str
    position: int  # номер строки на листе (с 1)
    person_name: str | None
    role: str | None
    inputs: dict[str, float | None]
    sheet_rub: dict[str, float | None]  # цифры таблицы для сверки с пересчётом
    warnings: list[dict] = field(default_factory=list)
    row_key: str = ""
    cols: dict[str, int] = field(default_factory=dict)  # поле -> номер колонки листа (с 0)


def _group_starts(group_row: list, width: int) -> dict[str, int]:
    """Колонка начала каждой группы шапки (БМП/ОП/ФАКТ/Прочие/Согласовано).
    Объединённые ячейки отдают значение только в первой колонке — этого достаточно."""
    starts: dict[str, int] = {}
    for idx in range(min(len(group_row), width)):
        text = norm(str(group_row[idx])) if group_row[idx] is not None else ""
        if not text:
            continue
        if "бмп" in text:
            starts.setdefault("bmp", idx)
        elif text.startswith("оп"):
            starts.setdefault("op", idx)
        elif "факт" in text:
            starts.setdefault("fact", idx)
        elif "прочие" in text:
            starts.setdefault("other", idx)
        elif "согласовано" in text:
            starts.setdefault("agreed", idx)
    return starts


def parse_project_tab(rows: list[list]) -> list[ParsedProjectRow] | None:
    """Разбор вкладки проекта. None — это не вкладка проекта (нет шапки с «ФИО»).

    Структура (проверена по всем вкладкам клиентов): две строки шапки, колонки A:B —
    метка месяца (объединена вниз), C ФИО, D Роль/Грейд, E ставка клиента, F себес,
    затем по 5 колонок на блок БМП/ОП/ФАКТ: доход (ч), доход (руб.), расход (ч),
    расход (руб.), результат (руб.); дальше «Прочие расходы» и «Согласовано»."""
    header_idx = next(
        (i for i, r in enumerate(rows[:8]) if any(norm(str(x)) == "фио" for x in r if x is not None)), None
    )
    if header_idx is None:
        return None
    labels = rows[header_idx]
    group_row = rows[header_idx - 1] if header_idx >= 1 else []

    fio_col = next(i for i, x in enumerate(labels) if norm(str(x)) == "фио")
    role_col = fio_col + 1
    client_col = next((i for i, x in enumerate(labels) if "клиент" in norm(str(x))), fio_col + 2)
    cost_col = next((i for i, x in enumerate(labels) if "себес" in norm(str(x))), fio_col + 3)
    starts = _group_starts(group_row, max(len(labels), len(group_row)))
    if not all(k in starts for k in BLOCKS):
        return None

    cols: dict[str, int] = {
        "person_name": fio_col, "role": role_col, "client_rate": client_col, "cost_rate": cost_col,
    }
    for block in BLOCKS:
        cols[f"{block}_income_hours"] = starts[block]
        cols[f"{block}_expense_hours"] = starts[block] + 2
    if "other" in starts:
        cols["other_expenses"] = starts["other"]
    if "agreed" in starts:
        cols["agreed_income_hours"] = starts["agreed"]
        cols["agreed_income_rub"] = starts["agreed"] + 1

    parsed: list[ParsedProjectRow] = []
    label = ""
    for offset, row in enumerate(rows[header_idx + 1 :], start=header_idx + 2):
        def cell(col: int):
            return row[col] if col < len(row) else None

        head_text = norm(" ".join(str(cell(c)) for c in range(0, fio_col + 1) if cell(c) not in (None, "")))
        if "итого" in head_text:
            continue
        month_text = str(cell(0) or "").strip()
        if month_text:
            label = re.sub(r"\s+", " ", month_text.replace("\n", " ")).strip()

        warnings: list[dict] = []
        inputs: dict[str, float | None] = {
            "client_rate": _parse_number(cell(client_col), warnings, "client_rate"),
            "cost_rate": _parse_number(cell(cost_col), warnings, "cost_rate"),
        }
        sheet_rub: dict[str, float | None] = {}
        for block in BLOCKS:
            s = starts[block]
            inputs[f"{block}_income_hours"] = _parse_number(cell(s), warnings, f"{block}_income_hours")
            sheet_rub[f"{block}_income_rub"] = _parse_number(cell(s + 1), warnings, f"{block}_income_rub")
            inputs[f"{block}_expense_hours"] = _parse_number(cell(s + 2), warnings, f"{block}_expense_hours")
            sheet_rub[f"{block}_expense_rub"] = _parse_number(cell(s + 3), warnings, f"{block}_expense_rub")
            sheet_rub[f"{block}_result_rub"] = _parse_number(cell(s + 4), warnings, f"{block}_result_rub")
        inputs["other_expenses"] = (
            _parse_number(cell(starts["other"]), warnings, "other_expenses") if "other" in starts else None
        )
        if "agreed" in starts:
            inputs["agreed_income_hours"] = _parse_number(cell(starts["agreed"]), warnings, "agreed_income_hours")
            inputs["agreed_income_rub"] = _parse_number(cell(starts["agreed"] + 1), warnings, "agreed_income_rub")
        else:
            inputs["agreed_income_hours"] = None
            inputs["agreed_income_rub"] = None

        name = str(cell(fio_col) or "").strip() or None
        role = str(cell(role_col) or "").strip() or None
        has_numbers = any(v is not None for v in inputs.values())
        if not has_numbers and not name:
            continue  # пустая строка-разделитель
        parsed.append(
            ParsedProjectRow(
                period_label=label,
                position=offset,
                person_name=name,
                role=role,
                inputs=inputs,
                sheet_rub=sheet_rub,
                warnings=warnings,
                cols=cols,
            )
        )

    # ключ сопоставления со строкой при повторном синке: (месяц, ФИО, роль, n-й дубль)
    seen: dict[tuple, int] = {}
    for p in parsed:
        base = (norm(p.period_label), norm(p.person_name), norm(p.role))
        seq = seen.get(base, 0)
        seen[base] = seq + 1
        p.row_key = "|".join([*base, str(seq)])
    return parsed


# ── пересчёт ───────────────────────────────────────────────────────────────

def _num(v) -> float | None:
    return None if v is None else float(v)


def compute_row(values: dict) -> dict[str, float | None]:
    """Расчётные колонки как формулы таблицы: доход = часы дохода × ставка клиента,
    расход = часы расхода × себес, результат = доход − расход. Нет входа — нет результата
    (None), нули не подставляются."""
    client = _num(values.get("client_rate"))
    cost = _num(values.get("cost_rate"))
    out: dict[str, float | None] = {}
    for block in BLOCKS:
        ih = _num(values.get(f"{block}_income_hours"))
        eh = _num(values.get(f"{block}_expense_hours"))
        income = round(ih * client, 2) if ih is not None and client is not None else None
        expense = round(eh * cost, 2) if eh is not None and cost is not None else None
        out[f"{block}_income_rub"] = income
        out[f"{block}_expense_rub"] = expense
        out[f"{block}_result_rub"] = (
            round(income - expense, 2) if income is not None and expense is not None else None
        )
    return out


def compute_totals(rows: list[dict]) -> dict[str, float]:
    """Строка «Итого»: суммы часов и расчётных рублей по строкам блока."""
    keys = [k for b in BLOCKS for k in (f"{b}_income_hours", f"{b}_expense_hours")]
    keys += ["other_expenses", "agreed_income_hours", "agreed_income_rub"]
    keys += [f"{b}_{kind}_rub" for b in BLOCKS for kind in ("income", "expense", "result")]
    totals = {k: 0.0 for k in keys}
    for r in rows:
        for k in keys:
            v = r.get(k)
            if v is not None:
                totals[k] += float(v)
    return {k: round(v, 2) for k, v in totals.items()}


def col_letter(index: int) -> str:
    """Номер колонки (с 0) -> буква A1: 0 -> A, 25 -> Z, 26 -> AA."""
    letters = ""
    n = index + 1
    while n:
        n, rem = divmod(n - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def alt_totals(rows: list[dict]) -> dict[str, float]:
    """Итого по набору входов строк (часы, ставки, прочие расходы…): рубли считаются теми же формулами,
    что и в таблице проекта. Нужен, чтобы сверить таблицу целиком: что было бы в «Итого», если принять
    значения таблицы бухгалтера или значения Jira."""
    return compute_totals([{**r, **compute_row(r)} for r in rows])


def rub_mismatches(inputs: dict, sheet_rub: dict) -> list[dict]:
    """Расхождения между пересчётом и цифрами таблицы (>копейки): предупреждения, чтобы
    не молчать, если в таблице рубли введены не формулой."""
    computed = compute_row(inputs)
    result = []
    for key, mine in computed.items():
        theirs = sheet_rub.get(key)
        if mine is None or theirs is None:
            continue
        if abs(mine - theirs) > _TOLERANCE:
            result.append({"column": key, "computed": mine, "sheet": theirs})
    return result


# ── слияние с защитой правок ───────────────────────────────────────────────

def _same(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        # хранение — 6 знаков: ставка 1000/1,05 не должна «меняться» при каждом синке
        return round(float(a), 6) == round(float(b), 6)
    return str(a) == str(b)


def _material(a, b) -> bool:
    """Изменение, достойное истории: числа — от копейки, текст — любое различие."""
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) >= 0.01
    return not _same(a, b)


@dataclass
class RowChange:
    """Что синк делает с существующей строкой."""
    set_values: dict = field(default_factory=dict)       # поле -> новое значение
    sheet_values: dict = field(default_factory=dict)     # снимок значений таблицы
    history: list[tuple[str, object, object]] = field(default_factory=list)  # (поле, было, стало)
    protected_conflicts: list[str] = field(default_factory=list)  # правленые поля, где таблица иная


def merge_row(current: dict, edited: set[str], parsed: ParsedProjectRow) -> RowChange:
    """current — текущие значения строки (поле -> значение), edited — поля, правленные у нас.
    Правленое не перезаписывается; остальное берётся из таблицы, история — по пяти левым."""
    change = RowChange()
    sheet = {**parsed.inputs, "person_name": parsed.person_name, "role": parsed.role}
    change.sheet_values = sheet
    for name in EDITABLE_FIELDS:
        theirs = sheet.get(name)
        mine = current.get(name)
        if name in edited:
            if not _same(mine, theirs):
                change.protected_conflicts.append(name)
            continue
        if not _same(mine, theirs):
            change.set_values[name] = theirs
            if name in HISTORY_FIELDS and _material(mine, theirs):
                change.history.append((name, mine, theirs))
    return change


def discrepancies(current: dict, edited: set[str], sheet_values: dict, acked: dict) -> dict[str, dict]:
    """Расхождения «моё ≠ таблица» по правленым полям; подтверждённое пользователем
    значение таблицы (acked) повторно не показывается, пока таблица не изменилась."""
    result: dict[str, dict] = {}
    for name in edited:
        mine, theirs = current.get(name), sheet_values.get(name)
        if _same(mine, theirs):
            continue
        if name in acked and _same(acked[name], theirs):
            continue
        result[name] = {"mine": mine, "sheet": theirs}
    return result


def _compatible(a: str | None, b: str | None) -> bool:
    """Значения «про одно и то же»: равны или одно из них пусто (появилось/пропало)."""
    na, nb = norm(a), norm(b)
    return na == nb or not na or not nb


def match_renamed_rows(orphans: list[dict], candidates: list[ParsedProjectRow]) -> dict[str, str]:
    """Строки, которые «потеряли» ключ только из-за того, что в таблице появилось (или
    пропало) ФИО/роль: тот же месяц, та же строка листа, ФИО и роль совместимы
    (равны или одно пусто). Ключ строки включает ФИО, поэтому без этого сопоставления
    строка пометилась бы «пропала из таблицы» вместе с нашими правками, а рядом
    появился бы дубль.

    orphans — строки БД, не нашедшие пары по ключу: {row_key, period_label, position,
    person_name, role}; candidates — разобранные строки без пары по ключу.
    Возвращает {ключ кандидата: ключ строки БД}; соответствие один к одному."""
    result: dict[str, str] = {}
    used: set[str] = set()
    for cand in candidates:
        for orphan in orphans:
            if orphan["row_key"] in used:
                continue
            if norm(orphan["period_label"]) != norm(cand.period_label):
                continue
            if orphan["position"] != cand.position:
                continue
            if not (_compatible(orphan["person_name"], cand.person_name) and _compatible(orphan["role"], cand.role)):
                continue
            result[cand.row_key] = orphan["row_key"]
            used.add(orphan["row_key"])
            break
    return result


# ── БД ─────────────────────────────────────────────────────────────────────

def _row_values(row: OutsourceProjectRow) -> dict:
    values = {name: getattr(row, name) for name in EDITABLE_FIELDS}
    return {k: (float(v) if v is not None and k in INPUT_FIELDS else v) for k, v in values.items()}


async def sync_project_tab(
    db: AsyncSession, gid: int, title: str, parsed: list[ParsedProjectRow], partial: bool = False, commit: bool = True
) -> dict:
    """Применяет разобранную вкладку к БД: новые строки вставляются, существующие
    обновляются с защитой правок, пропавшие помечаются, а не удаляются.

    `partial` — импорт файла/ссылки: строки, которых нет в загрузке, не считаются пропавшими и не
    переименовываются; `commit=False` — только посчитать (вызывающий откатывает транзакцию)."""
    now = datetime.utcnow()
    existing_rows = (
        await db.execute(select(OutsourceProjectRow).where(OutsourceProjectRow.tab_gid == gid))
    ).scalars().all()
    by_key = {r.row_key: r for r in existing_rows}
    seen: set[str] = set()
    stats = {"inserted": 0, "updated": 0, "unchanged": 0, "missing": 0, "conflicts": 0, "rekeyed": 0}

    # ФИО/роль появились (или пропали) в таблице — ключ строки сменился: находим «ту же»
    # строку по месяцу и положению на листе, чтобы не терять правки и не плодить дубли
    parsed_keys = {p.row_key for p in parsed}
    candidates = [p for p in parsed if p.row_key not in by_key]
    orphans = [
        {"row_key": r.row_key, "period_label": r.period_label, "position": r.position,
         "person_name": r.person_name, "role": r.role}
        for r in existing_rows
        if r.row_key not in parsed_keys and not r.row_key.startswith((JIRA_KEY_PREFIX, "import:"))
    ]
    if candidates and orphans and not partial:
        for new_key, old_key in match_renamed_rows(orphans, candidates).items():
            if new_key in by_key:
                continue
            row = by_key.pop(old_key)
            row.row_key = new_key
            by_key[new_key] = row
            stats["rekeyed"] += 1

    for p in parsed:
        seen.add(p.row_key)
        warnings = [*p.warnings, *({"mismatch": m} for m in rub_mismatches(p.inputs, p.sheet_rub))]
        row = by_key.get(p.row_key)
        if row is None:
            values = {**p.inputs, "person_name": p.person_name, "role": p.role}
            db.add(
                OutsourceProjectRow(
                    id=uuid.uuid4(),
                    tab_gid=gid,
                    tab_title=title,
                    period_label=p.period_label,
                    row_key=p.row_key,
                    position=p.position,
                    sheet_values=_json_safe(values),
                    sheet_cols=p.cols,
                    edited_fields=[],
                    acked_values={},
                    parse_warnings=warnings or None,
                    last_seen_at=now,
                    created_at=now,
                    updated_at=now,
                    **values,
                )
            )
            stats["inserted"] += 1
            continue

        edited = set(row.edited_fields or [])
        change = merge_row(_row_values(row), edited, p)
        changed = bool(change.set_values)
        for name, value in change.set_values.items():
            setattr(row, name, value)
        for name, old, new in change.history:
            db.add(
                OutsourceProjectRowHistory(
                    row_id=row.id, changed_at=now, changed_by="sync", field=name,
                    old_value=None if old is None else str(old),
                    new_value=None if new is None else str(new),
                    period_label=row.period_label,
                )
            )
        row.sheet_values = _json_safe(change.sheet_values)
        row.tab_title = title
        row.position = p.position
        row.sheet_cols = p.cols
        row.parse_warnings = warnings or None
        row.missing_in_sheet = False
        row.last_seen_at = now
        if changed:
            row.updated_at = now
            stats["updated"] += 1
        else:
            stats["unchanged"] += 1
        stats["conflicts"] += len(change.protected_conflicts)

    for key, row in by_key.items():
        if key not in seen and not row.missing_in_sheet and not partial and not key.startswith((JIRA_KEY_PREFIX, "import:")):
            row.missing_in_sheet = True
            stats["missing"] += 1
    if commit:
        await db.commit()
    return stats


def _json_safe(values: dict) -> dict:
    return {k: (float(v) if isinstance(v, (int, float)) else v) for k, v in values.items()}


async def sync_all_project_tabs() -> dict:
    """Все вкладки проектов «Бюджета Аутсорса»: у каждой своя ошибка, сбой одной
    не мешает остальным."""
    from app.config import get_settings
    from app.db.database import AsyncSessionLocal
    from app.services.sheets_client import GoogleSheetsClient, _cached_tabs, _tabs_cache

    settings = get_settings()
    if not settings.google_sheets_service_account_json_b64:
        return {"skipped": True}
    sid = settings.google_outsource_budget_spreadsheet_id
    _tabs_cache.pop(sid, None)  # актуальный список вкладок при каждом синке
    tabs = await _cached_tabs(sid) or []
    client = GoogleSheetsClient(settings.google_sheets_service_account_json_b64)
    totals = {"tabs": 0, "inserted": 0, "updated": 0, "unchanged": 0, "missing": 0, "conflicts": 0, "rekeyed": 0}
    errors: dict[str, str] = {}
    try:
        for tab in tabs:
            if not is_project_tab_title(tab["title"]):
                continue
            try:
                rows = await client.get_values(sid, tab["title"])
                parsed = parse_project_tab(rows)
                if parsed is None:
                    continue
                async with AsyncSessionLocal() as db:
                    stats = await sync_project_tab(db, tab["gid"], tab["title"], parsed)
                totals["tabs"] += 1
                for k in ("inserted", "updated", "unchanged", "missing", "conflicts", "rekeyed"):
                    totals[k] += stats[k]
            except Exception as exc:  # noqa: BLE001 — вкладка изолирована
                logger.warning("outsource_projects: вкладка «{}» не засинкана — {}", tab["title"], exc)
                errors[tab["title"]] = f"{type(exc).__name__}: {str(exc)[:120]}"
    finally:
        await client.aclose()
    # часы Jira в пустые «Факт → Расход (ч)» (привязка людей по ФИО, #39)
    try:
        from app.services.outsource_jira_hours import apply_jira_hours

        async with AsyncSessionLocal() as db:
            totals["jira_hours"] = await apply_jira_hours(db)
    except Exception as exc:  # noqa: BLE001 — часы Jira не должны ронять синк таблиц
        logger.warning("outsource_projects: часы Jira не подставлены — {}", exc)
    if errors:
        totals["errors"] = errors
    return totals

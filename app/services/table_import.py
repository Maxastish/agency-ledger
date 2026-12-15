"""Импорт таблицы проекта по ссылке на Google Таблицу или из файла (.xlsx / .csv).

Файл/таблица должны быть в формате вкладки проекта «Бюджета Аутсорса» (шапка с «ФИО», блоки
БМП / ОП / ФАКТ) — разбирает тот же `parse_project_tab`, что и обычная синхронизация. Загруженные строки
получают ключ `import:…`: обычный синк таблицы бухгалтера их не трогает и не помечает пропавшими, а их
значения хранятся как «значения таблицы» (для сверки и «Принять все расхождения»).
"""

from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime

from app.services.outsource_projects import ParsedProjectRow, norm, parse_project_tab

IMPORT_KEY_PREFIX = "import:"
MAX_FILE_BYTES = 5 * 1024 * 1024


class ImportError_(Exception):
    """Понятная пользователю причина, почему импорт не удался."""


def parse_spreadsheet_url(url: str) -> tuple[str, int | None]:
    """Ссылка на Google Таблицу -> (id файла, gid вкладки или None)."""
    m = re.search(r"/spreadsheets/d/([A-Za-z0-9_-]+)", url or "")
    if not m:
        raise ImportError_("Не похоже на ссылку Google Таблицы (нужен адрес вида docs.google.com/spreadsheets/d/…).")
    gid = re.search(r"[#&?]gid=(\d+)", url)
    return m.group(1), int(gid.group(1)) if gid else None


def _clean_cell(value):
    if isinstance(value, (datetime, date)):
        return value.strftime("%d.%m.%Y")
    return value


def grids_from_xlsx(data: bytes) -> dict[str, list[list]]:
    from openpyxl import load_workbook

    try:
        wb = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    except Exception as exc:  # noqa: BLE001
        raise ImportError_("Не удалось открыть файл как .xlsx — проверьте формат.") from exc
    grids: dict[str, list[list]] = {}
    for ws in wb.worksheets:
        grids[ws.title] = [[_clean_cell(c) for c in row] for row in ws.iter_rows(values_only=True)]
    return grids


def grids_from_csv(data: bytes) -> dict[str, list[list]]:
    for encoding in ("utf-8-sig", "cp1251"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ImportError_("Не удалось прочитать файл: кодировка не UTF-8 и не Windows-1251.")
    sample = text[:4096]
    delimiter = ";" if sample.count(";") > sample.count(",") else ","
    rows = [list(r) for r in csv.reader(io.StringIO(text), delimiter=delimiter)]
    return {"CSV": [[(c if c != "" else None) for c in r] for r in rows]}


def grids_from_file(filename: str, data: bytes) -> dict[str, list[list]]:
    if len(data) > MAX_FILE_BYTES:
        raise ImportError_("Файл больше 5 МБ.")
    name = (filename or "").lower()
    if name.endswith((".xlsx", ".xlsm")):
        return grids_from_xlsx(data)
    if name.endswith((".csv", ".txt")):
        return grids_from_csv(data)
    raise ImportError_("Поддерживаются файлы .xlsx и .csv.")


def pick_parsed(
    grids: dict[str, list[list]], project_title: str, sheet: str | None = None
) -> tuple[str, list[ParsedProjectRow]]:
    """Вкладка файла, подходящая под таблицу проекта: заданная имя, иначе с названием проекта, иначе
    единственная распознанная. Несколько подходящих — просим указать."""
    if sheet:
        wanted = next((t for t in grids if norm(t) == norm(sheet)), None)
        if wanted is None:
            raise ImportError_(f"В файле нет вкладки «{sheet}». Есть: {', '.join(grids) or '—'}.")
        parsed = parse_project_tab(grids[wanted])
        if parsed is None:
            raise ImportError_(f"Вкладка «{wanted}» не похожа на таблицу проекта (нет шапки с «ФИО» и блоков БМП/ОП/ФАКТ).")
        return wanted, parsed
    recognized = {}
    for title, rows in grids.items():
        parsed = parse_project_tab(rows)
        if parsed is not None:
            recognized[title] = parsed
    if not recognized:
        raise ImportError_("Не нашёл таблицу проекта: нужна шапка с «ФИО» и блоками БМП / ОП / ФАКТ, как во вкладках клиентов.")
    by_title = [t for t in recognized if norm(t) == norm(project_title)]
    if by_title:
        return by_title[0], recognized[by_title[0]]
    if len(recognized) == 1:
        title = next(iter(recognized))
        return title, recognized[title]
    raise ImportError_(f"Подходящих вкладок несколько ({', '.join(recognized)}) — укажите, какую загружать.")


def mark_as_import(parsed: list[ParsedProjectRow]) -> list[ParsedProjectRow]:
    """Ключи импортированных строк получают префикс — они отдельны от строк обычного синка."""
    for p in parsed:
        if not p.row_key.startswith(IMPORT_KEY_PREFIX):
            p.row_key = IMPORT_KEY_PREFIX + p.row_key
    return parsed


async def read_google_grids(url: str, sheet: str | None, project_title: str) -> dict[str, list[list]]:
    """Значения вкладок Google Таблицы по ссылке (файл должен быть расшарен на сервис-аккаунт)."""
    import httpx

    from app.config import get_settings
    from app.services.sheets_client import GoogleSheetsClient, explain_sync_error

    settings = get_settings()
    if not settings.google_sheets_service_account_json_b64:
        raise ImportError_("На сервере не настроен доступ к Google Таблицам.")
    sid, gid = parse_spreadsheet_url(url)
    client = GoogleSheetsClient(settings.google_sheets_service_account_json_b64)
    try:
        try:
            tabs = await client.list_tabs(sid)
            if gid is not None:
                tabs = [t for t in tabs if t["gid"] == gid] or tabs
            elif sheet:
                tabs = [t for t in tabs if norm(t["title"]) == norm(sheet)] or tabs
            else:
                same = [t for t in tabs if norm(t["title"]) == norm(project_title)]
                tabs = same or tabs[:12]
            grids = {}
            for t in tabs:
                grids[t["title"]] = await client.get_values(sid, t["title"])
            return grids
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            if code in (403, 404):
                raise ImportError_(
                    "Нет доступа к таблице. Откройте доступ на чтение для сервисного аккаунта Google "
                    "или загрузите файл."
                ) from exc
            if code == 400:
                raise ImportError_("Google не принимает этот файл как Google Таблицу (например, это загруженный .xlsx) — загрузите его файлом.") from exc
            raise ImportError_(explain_sync_error(exc)) from exc
    finally:
        await client.aclose()

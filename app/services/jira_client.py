"""
Клиент Jira REST API + синхронизация часов по сотрудникам/периодам.

Аутентификация — Basic Auth (email + API-токен сисадмина), обычный
бесплатный нативный Jira API (/rest/api/3/worklog/*). Проверено вживую в
рамках этой сессии: Clockwork Timesheet пишет время как стандартный Jira
worklog через кнопку "Log Work" — платный Clockwork API не нужен.

Стратегия синхронизации — важно для идемпотентности:
`/rest/api/3/worklog/updated` отдаёт ТЕКУЩЕЕ состояние изменившихся worklog,
а не дельту часов. Если бы мы просто прибавляли их время к агрегату при
каждом прогоне, повторная синхронизация или правка уже засинканного worklog
задваивала бы часы. Поэтому для каждой затронутой тройки
(сотрудник, issue, период) агрегат в `jira_worklog_sync` не инкрементируется,
а полностью пересчитывается запросом всех worklog issue за период — это
дороже по числу запросов к Jira, но корректно при любом числе повторов.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

import httpx
from loguru import logger
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.database import AsyncSessionLocal
from app.models import Employee, JiraSyncRun, JiraWorklogDaily, JiraWorklogSync

DEFAULT_LOOKBACK_DAYS = 60

# Одновременных запросов к Jira Cloud — умеренно, чтобы не упереться в лимиты;
# при 429/5xx запрос повторяется (см. JiraClient._request).
JIRA_CONCURRENCY = 5
_RETRY_STATUSES = {429, 502, 503, 504}
_MAX_RETRIES = 4
_WORKLOG_PAGE_SIZE = 1000

# (email автора в нижнем регистре, день, секунд) — один worklog в сжатом виде
WorklogEntry = tuple[str, date, int]


def daily_hours_from_entries(
    entries: list[WorklogEntry], author_email: str, period_start: date, period_end: date
) -> dict[date, float]:
    """Часы автора по дням за период из уже прочитанных worklog задачи."""
    email = author_email.lower()
    daily_seconds: dict[date, int] = {}
    for entry_email, started, seconds in entries:
        if entry_email == email and period_start <= started <= period_end:
            daily_seconds[started] = daily_seconds.get(started, 0) + seconds
    return {d: round(s / 3600, 4) for d, s in daily_seconds.items()}


class JiraClient:
    def __init__(self, base_url: str, email: str, api_token: str):
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            auth=(email, api_token),
            timeout=30.0,
            headers={"Accept": "application/json"},
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _request(self, method: str, url: str, **kwargs) -> httpx.Response:
        """Запрос с повтором при ограничении скорости (429) и временных 5xx —
        ночной прогон не должен падать целиком из-за одного отказа Jira."""
        for attempt in range(_MAX_RETRIES + 1):
            resp = await self._client.request(method, url, **kwargs)
            if resp.status_code in _RETRY_STATUSES and attempt < _MAX_RETRIES:
                try:
                    delay = float(resp.headers.get("Retry-After", 2**attempt))
                except ValueError:
                    delay = 2**attempt
                await asyncio.sleep(min(delay, 30))
                continue
            resp.raise_for_status()
            return resp
        raise RuntimeError("unreachable")

    async def get_updated_worklog_ids(self, since_ms: int) -> list[int]:
        ids: list[int] = []
        since = since_ms
        while True:
            resp = await self._request("GET", "/rest/api/3/worklog/updated", params={"since": since})
            data = resp.json()
            ids.extend(v["worklogId"] for v in data.get("values", []))
            if data.get("lastPage", True):
                break
            since = data["until"]
        return ids

    async def get_worklogs(self, ids: list[int]) -> list[dict]:
        results: list[dict] = []
        for i in range(0, len(ids), 1000):
            batch = ids[i : i + 1000]
            resp = await self._request("POST", "/rest/api/3/worklog/list", json={"ids": batch})
            results.extend(resp.json())
        return results

    async def get_issue(self, issue_id: str) -> dict:
        resp = await self._request("GET", f"/rest/api/3/issue/{issue_id}", params={"fields": "project,summary"})
        return resp.json()

    async def search_issues(
        self, jql: str, fields: list[str], expand: str | None = None, page_size: int = 100
    ) -> list[dict]:
        """Все задачи по JQL (постранично, nextPageToken). expand="changelog" отдаёт
        историю статусов вместе с задачами — один запрос вместо запроса на задачу."""
        issues: list[dict] = []
        token: str | None = None
        while True:
            body: dict = {"jql": jql, "maxResults": page_size, "fields": fields}
            if expand:
                body["expand"] = expand
            if token:
                body["nextPageToken"] = token
            data = (await self._request("POST", "/rest/api/3/search/jql", json=body)).json()
            issues.extend(data.get("issues", []))
            token = data.get("nextPageToken")
            if not token or not data.get("issues"):
                break
        return issues

    async def get_custom_field_ids(self) -> dict[str, str]:
        """Имя поля -> id (customfield_NNNNN): ids в разных Jira разные, имена — наши."""
        data = (await self._request("GET", "/rest/api/3/field")).json()
        result: dict[str, str] = {}
        for f in data:
            if f.get("custom") and f.get("name") and f["name"] not in result:
                result[f["name"]] = f["id"]
        return result

    async def get_issue_worklog_entries(self, issue_id: str) -> list[WorklogEntry]:
        """Все worklog задачи за один обход: дальше из них по любому числу
        (сотрудник, период) считается агрегат без новых запросов к Jira —
        раньше задача перечитывалась заново для каждой такой пары."""
        entries: list[WorklogEntry] = []
        start_at = 0
        while True:
            resp = await self._request(
                "GET",
                f"/rest/api/3/issue/{issue_id}/worklog",
                params={"startAt": start_at, "maxResults": _WORKLOG_PAGE_SIZE},
            )
            data = resp.json()
            batch = data.get("worklogs", [])
            for w in batch:
                author_addr = (w.get("author") or {}).get("emailAddress")
                if not author_addr or not w.get("started"):
                    continue
                started = datetime.fromisoformat(w["started"][:19]).date()
                entries.append((author_addr.lower(), started, w.get("timeSpentSeconds", 0)))
            start_at += len(batch)
            if not batch or start_at >= data.get("total", start_at):
                break
        return entries

    async def get_issue_worklog_by_day(
        self, issue_id: str, author_email: str, period_start: date, period_end: date
    ) -> dict[date, float]:
        """Часы одного автора по дню за период (одна задача)."""
        entries = await self.get_issue_worklog_entries(issue_id)
        return daily_hours_from_entries(entries, author_email, period_start, period_end)

    async def fetch_issues_concurrently(
        self, issue_ids: list[str], with_issue: bool = False
    ) -> dict[str, tuple[dict | None, list[WorklogEntry]] | Exception]:
        """Worklog каждой задачи (и при with_issue — её карточка с проектом) —
        параллельно, но не больше JIRA_CONCURRENCY запросов одновременно. Сбой
        одной задачи не валит остальные: вместо результата лежит исключение."""
        sem = asyncio.Semaphore(JIRA_CONCURRENCY)

        async def one(issue_id: str):
            async with sem:
                issue = await self.get_issue(issue_id) if with_issue else None
                return issue, await self.get_issue_worklog_entries(issue_id)

        results = await asyncio.gather(*(one(i) for i in issue_ids), return_exceptions=True)
        return dict(zip(issue_ids, results))


def _month_end(period: date) -> date:
    next_month = period.replace(day=28) + timedelta(days=4)
    return next_month - timedelta(days=next_month.day)


# запас перед стартом прошлого прогона: worklog, изменённый в Jira уже после запроса
# «что обновилось», но до конца прогона, иначе потерялся бы
CURSOR_MARGIN = timedelta(hours=1)
MAX_LOOKBACK_DAYS = 365


def compute_cursor(
    last_clean_run_started: datetime | None,
    last_synced_at: datetime | None,
    now: datetime | None = None,
) -> datetime:
    """С какого момента просить у Jira изменившиеся worklog (aware UTC).

    Курсор — старт последнего прогона БЕЗ ошибок (минус запас): прогон, в котором
    ничего не нашлось, тоже двигает курсор. Раньше курсором было время последней
    изменённой записи часов — если новых часов давно не было (или все worklog у
    авторов без записи в «Сотрудниках»), он не двигался, и каждый прогон заново
    перечитывал всё с этой даты. Прогон с ошибками курсор не двигает: упавшие
    задачи будут перечитаны. Нет прогонов (старые данные до jira_sync_runs) —
    время последнего обновления часов; нет ничего — окно по умолчанию."""
    now = now or datetime.now(timezone.utc)
    floor = now - timedelta(days=MAX_LOOKBACK_DAYS)
    base = last_clean_run_started or last_synced_at
    if base is None:
        return now - timedelta(days=DEFAULT_LOOKBACK_DAYS)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)   # в БД — наивное UTC
    return max(base - CURSOR_MARGIN, floor)


async def _last_sync_cursor(db: AsyncSession) -> datetime:
    clean_started = (
        await db.execute(select(func.max(JiraSyncRun.started_at)).where(JiraSyncRun.errors == 0))
    ).scalar_one_or_none()
    synced = (await db.execute(select(func.max(JiraWorklogSync.synced_at)))).scalar_one_or_none()
    return compute_cursor(clean_started, synced)


async def backfill_issue_summaries(db: AsyncSession, client, chunk: int = 50, limit: int = 1000) -> int:
    """Названия задач у строк, засинканных до появления поля (018): ключи без названия
    читаются пачками одним JQL. Идемпотентно и дёшево, когда добавлять нечего; ошибка
    не должна ломать синк часов — вызывающий код её глотает."""
    keys = [
        r[0]
        for r in (
            await db.execute(
                select(JiraWorklogSync.jira_issue_key)
                .where(JiraWorklogSync.issue_summary.is_(None))
                .distinct()
                .limit(limit)
            )
        ).all()
    ]
    updated = 0
    for start in range(0, len(keys), chunk):
        part = keys[start : start + chunk]
        issues = await client.search_issues(f"key in ({','.join(part)})", ["summary"])
        for issue in issues:
            summary = (issue.get("fields") or {}).get("summary")
            if not summary:
                continue
            result = await db.execute(
                select(JiraWorklogSync).where(
                    JiraWorklogSync.jira_issue_key == issue["key"], JiraWorklogSync.issue_summary.is_(None)
                )
            )
            for row in result.scalars().all():
                row.issue_summary = summary
                updated += 1
    return updated


async def _backfill_summaries_safe(db: AsyncSession, client) -> None:
    try:
        count = await backfill_issue_summaries(db, client)
        if count:
            await db.commit()
            logger.info("jira_client: названия задач дозаполнены у {} строк", count)
    except Exception as exc:  # noqa: BLE001 — названия не критичны для часов
        await db.rollback()
        logger.warning("jira_client: не удалось дозаполнить названия задач — {}", exc)


async def _employees_by_email(db: AsyncSession) -> dict[str, Employee]:
    """Сотрудники по email — включая деактивированных: часы, затреканные до увольнения (или
    человеком, которого потом деактивировали), по-прежнему принадлежат ему и нужны для выручки.
    При двух записях с одним email активная приоритетнее."""
    result = await db.execute(select(Employee).where(Employee.email.is_not(None)))
    by_email: dict[str, Employee] = {}
    for e in sorted(result.scalars().all(), key=lambda e: e.is_active):  # неактивные первыми — активные перезапишут
        by_email[e.email.lower()] = e
    return by_email


async def _upsert_worklog_sync(
    db: AsyncSession, employee_id, issue_key: str, project_key: str, period: date, hours: float,
    issue_summary: str | None = None,
) -> None:
    result = await db.execute(
        select(JiraWorklogSync).where(
            JiraWorklogSync.employee_id == employee_id,
            JiraWorklogSync.jira_issue_key == issue_key,
            JiraWorklogSync.period == period,
        )
    )
    row = result.scalar_one_or_none()
    if row:
        row.hours = hours
        if issue_summary:
            row.issue_summary = issue_summary
        row.synced_at = datetime.utcnow()
    else:
        db.add(
            JiraWorklogSync(
                employee_id=employee_id,
                jira_issue_key=issue_key,
                jira_project_key=project_key,
                period=period,
                hours=hours,
                issue_summary=issue_summary,
            )
        )


async def _upsert_worklog_daily(
    db: AsyncSession, employee_id, issue_key: str, project_key: str, work_date: date, hours: float
) -> None:
    result = await db.execute(
        select(JiraWorklogDaily).where(
            JiraWorklogDaily.employee_id == employee_id,
            JiraWorklogDaily.jira_issue_key == issue_key,
            JiraWorklogDaily.work_date == work_date,
        )
    )
    row = result.scalar_one_or_none()
    if row:
        row.hours = hours
        row.synced_at = datetime.utcnow()
    else:
        db.add(
            JiraWorklogDaily(
                employee_id=employee_id,
                jira_issue_key=issue_key,
                jira_project_key=project_key,
                work_date=work_date,
                hours=hours,
            )
        )


async def import_employees_from_worklog_authors(db: AsyncSession, lookback_days: int = 90) -> dict:
    """Заводит/обновляет Employee по авторам worklog'ов из Jira за
    lookback_days — email + displayName как есть в Jira, без выдумывания/
    причёсывания ФИО (см. CLAUDE.md, правило о невыдуманных данных). Для
    уже существующего по email сотрудника ФИО подтягивается заново из
    Jira при расхождении — ожидаемый повторный сценарий: человек поправил
    профиль в Jira (было только имя/логин), потом снова нажали импорт.
    Ставку/форму занятости (employment_periods) не трогает — это
    бизнес-решение, доступное только admin/бухгалтеру вручную."""
    settings = get_settings()
    if not settings.jira_api_token:
        logger.warning("jira_client: JIRA_API_TOKEN не задан, импорт сотрудников пропущен")
        return {"skipped": True}

    client = JiraClient(settings.jira_base_url, settings.jira_email, settings.jira_api_token)
    try:
        since = datetime.now(timezone.utc) - timedelta(days=lookback_days)
        since_ms = int(since.timestamp() * 1000)
        ids = await client.get_updated_worklog_ids(since_ms)
        worklogs = await client.get_worklogs(ids)
    finally:
        await client.aclose()

    authors: dict[str, str] = {}
    jira_inactive: set[str] = set()   # аккаунт деактивирован в Jira — это уже не работающий сотрудник
    for w in worklogs:
        a = w.get("author") or {}
        email = a.get("emailAddress")
        name = a.get("displayName")
        if email and name:
            authors[email.lower()] = name
            if a.get("active") is False:
                jira_inactive.add(email.lower())

    result = await db.execute(select(Employee).where(Employee.email.is_not(None)))
    existing_by_email = {e.email.lower(): e for e in result.scalars().all()}

    created = updated = unchanged = 0
    for email, name in authors.items():
        existing = existing_by_email.get(email)
        if existing is None:
            # часы бывших сотрудников нужны для выручки, поэтому заводим и их — но неактивными
            db.add(Employee(full_name=name, email=email, is_active=email not in jira_inactive))
            created += 1
        elif existing.full_name != name:
            existing.full_name = name
            updated += 1
        else:
            unchanged += 1
    await db.commit()

    logger.info(
        "jira_client: импорт сотрудников из Jira — найдено {} авторов, создано {}, обновлено ФИО {}, без изменений {}",
        len(authors), created, updated, unchanged,
    )
    return {"found_authors": len(authors), "created": created, "updated": updated, "unchanged": unchanged}


async def backfill_daily_hours(periods: list[date]) -> dict:
    """Дозаполняет jira_worklog_daily задним числом для периодов, которые
    уже засинканы в jira_worklog_sync (помесячно), но были синканы до того,
    как появилась дневная разбивка. Источник пар (сотрудник, issue) —
    уже существующие строки jira_worklog_sync за эти периоды, не полный
    повторный обход Jira с нуля."""
    settings = get_settings()
    if not settings.jira_api_token:
        logger.warning("jira_client: JIRA_API_TOKEN не задан, бэкфилл дневных часов пропущен")
        return {"skipped": True}

    client = JiraClient(settings.jira_base_url, settings.jira_email, settings.jira_api_token)
    try:
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(JiraWorklogSync, Employee.email)
                .join(Employee, Employee.id == JiraWorklogSync.employee_id)
                .where(JiraWorklogSync.period.in_(periods))
            )
            rows = result.all()

            # как и в ночном синке: каждая задача читается один раз, параллельно
            issue_keys = list({ws.jira_issue_key for ws, email in rows if email})
            fetched = await client.fetch_issues_concurrently(issue_keys)

            success, errors = 0, 0
            for worklog_sync, employee_email in rows:
                if not employee_email:
                    continue
                try:
                    result = fetched[worklog_sync.jira_issue_key]
                    if isinstance(result, Exception):
                        raise result
                    daily_hours = daily_hours_from_entries(
                        result[1], employee_email, worklog_sync.period, _month_end(worklog_sync.period)
                    )
                    for work_date, hrs in daily_hours.items():
                        await _upsert_worklog_daily(
                            db,
                            worklog_sync.employee_id,
                            worklog_sync.jira_issue_key,
                            worklog_sync.jira_project_key,
                            work_date,
                            hrs,
                        )
                    success += 1
                except Exception as exc:
                    logger.error(
                        "jira_client: ошибка бэкфилла дневных часов issue={} employee={}: {}",
                        worklog_sync.jira_issue_key, worklog_sync.employee_id, exc,
                    )
                    errors += 1

            await db.commit()
            logger.info(
                "jira_client: бэкфилл дневных часов завершён — {} записей, {} ошибок за периоды {}",
                success, errors, periods,
            )
            return {"processed": success, "errors": errors}
    finally:
        await client.aclose()


async def get_sync_status(db: AsyncSession) -> dict:
    settings = get_settings()
    result = await db.execute(select(func.max(JiraWorklogSync.synced_at)))
    last_synced_at = result.scalar_one_or_none()
    last_run_result = await db.execute(select(JiraSyncRun).order_by(JiraSyncRun.finished_at.desc()).limit(1))
    return {
        "configured": bool(settings.jira_api_token),
        "last_synced_at": last_synced_at,
        "last_run": last_run_result.scalar_one_or_none(),
        "last_error": _last_error,
    }


# Последний сбой прогона — в памяти процесса (как last_error у Google-синка): сбойный
# прогон не пишет строку в jira_sync_runs, и раньше такая ошибка была видна только в
# логах, а интерфейс просто ждал. Сбрасывается успешным прогоном.
_last_error: dict | None = None


def explain_jira_error(exc: Exception) -> str:
    """Человеческое объяснение сбоя Jira вместо сырого исключения."""
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if code == 401:
            return (
                "Jira отклонила токен (401): он недействителен, отозван или истёк. "
                "Создайте новый API-токен на id.atlassian.com → Security → API tokens и "
                "обновите JIRA_API_TOKEN на сервере."
            )
        if code == 403:
            return "Jira отказала в доступе (403): у аккаунта токена нет прав на чтение worklog."
        if code == 429:
            return "Jira ограничила частоту запросов (429) и не пустила после повторов. Попробуйте позже."
        if code >= 500:
            return f"Jira временно недоступна ({code}). Попробуйте позже."
        return f"Jira ответила ошибкой {code}."
    if isinstance(exc, httpx.TimeoutException):
        return "Jira не ответила вовремя. Попробуйте позже."
    if isinstance(exc, httpx.TransportError):
        return "Не удалось подключиться к Jira — проверьте сеть сервера."
    return f"Синхронизация упала: {type(exc).__name__}. Подробности — в логах сервера."


async def _record_run(
    db: AsyncSession,
    started_at: datetime,
    touched: int,
    success: int,
    errors: int,
    payroll: dict | None,
) -> None:
    """Сохраняет итог прогона, чтобы GET /status показывал не только время
    последней синхронизации, а сколько часов обновилось/сколько ошибок —
    раньше это было видно только в логах сервера."""
    payroll = payroll or {}
    db.add(
        JiraSyncRun(
            started_at=started_at,
            touched=touched,
            success=success,
            errors=errors,
            payroll_created=payroll.get("created", 0),
            payroll_updated=payroll.get("updated", 0),
            payroll_skipped=payroll.get("skipped", 0),
        )
    )
    await db.commit()


def _months_back_start(today: date, months_back: int) -> date:
    year, month = today.year, today.month - months_back
    while month < 1:
        year, month = year - 1, month + 12
    return date(year, month, 1)


async def reconcile_recent_worklogs(db: AsyncSession, client, months_back: int = 1, today: date | None = None) -> dict:
    """Сверка с Jira по свежим месяцам: учтённые у нас часы перечитываются из задач, и то, что
    в Jira удалено/перенесено/уменьшено, исправляется у нас.

    Нужна потому, что синк берёт только ИЗМЕНЁННЫЕ worklog (`worklog/updated`), а удалённый
    worklog оттуда пропадает бесследно — удалённый час навсегда оставался бы у нас (расхождение
    удалённый worklog в задаче прошлого месяца). Берём текущий и `months_back` предыдущих месяцев."""
    start = _months_back_start(today or date.today(), months_back)
    rows = (
        await db.execute(select(JiraWorklogSync).where(JiraWorklogSync.period >= start))
    ).scalars().all()
    stats = {"issues": 0, "checked": 0, "fixed": 0, "removed": 0, "errors": 0}
    if not rows:
        return stats
    emails = {
        e.id: e.email.lower()
        for e in (await db.execute(select(Employee).where(Employee.email.is_not(None)))).scalars().all()
    }
    by_issue: dict[str, list[JiraWorklogSync]] = defaultdict(list)
    for row in rows:
        by_issue[row.jira_issue_key].append(row)
    stats["issues"] = len(by_issue)
    fetched = await client.fetch_issues_concurrently(list(by_issue))

    changed: set[tuple] = set()
    for issue_key, issue_rows in by_issue.items():
        result = fetched[issue_key]
        if isinstance(result, Exception):
            logger.warning("jira_client: сверка — не прочитана задача {}: {}", issue_key, result)
            stats["errors"] += 1
            continue
        _, entries = result
        for row in issue_rows:
            email = emails.get(row.employee_id)
            if not email:
                continue
            stats["checked"] += 1
            end = _month_end(row.period)
            daily = daily_hours_from_entries(entries, email, row.period, end)
            total = round(sum(daily.values()), 4)
            days = (
                await db.execute(
                    select(JiraWorklogDaily).where(
                        JiraWorklogDaily.employee_id == row.employee_id,
                        JiraWorklogDaily.jira_issue_key == issue_key,
                        JiraWorklogDaily.work_date >= row.period,
                        JiraWorklogDaily.work_date <= end,
                    )
                )
            ).scalars().all()
            if total <= 0:
                for d in days:
                    await db.delete(d)
                await db.delete(row)
                stats["removed"] += 1
                changed.add((row.employee_id, row.period))
                continue
            touched = False
            if abs(float(row.hours) - total) > 0.00005:
                row.hours = total
                row.synced_at = datetime.utcnow()
                touched = True
            existing_days = {d.work_date: d for d in days}
            for work_date, hrs in daily.items():
                d = existing_days.get(work_date)
                if d is None:
                    await _upsert_worklog_daily(db, row.employee_id, issue_key, row.jira_project_key, work_date, hrs)
                    touched = True
                elif abs(float(d.hours) - hrs) > 0.00005:
                    d.hours = hrs
                    d.synced_at = datetime.utcnow()
                    touched = True
            for work_date, d in existing_days.items():
                if work_date not in daily:
                    await db.delete(d)
                    touched = True
            if touched:
                stats["fixed"] += 1
                changed.add((row.employee_id, row.period))
    if changed:
        from app.services.payroll_sync import sync_hours_to_payroll

        await db.flush()
        await sync_hours_to_payroll(db, {c[0] for c in changed}, {c[1] for c in changed})
    await db.commit()
    return stats


async def _reconcile_safe(db: AsyncSession, client) -> dict | None:
    try:
        stats = await reconcile_recent_worklogs(db, client)
        if stats["fixed"] or stats["removed"]:
            logger.info("jira_client: сверка с Jira — {}", stats)
        return stats
    except Exception as exc:  # noqa: BLE001 — сверка не должна ломать основной синк
        await db.rollback()
        logger.warning("jira_client: сверка с Jira не удалась — {}", exc)
        return None


async def run_nightly_sync(since: datetime | None = None) -> dict:
    """Прогон синхронизации. Сбой не пробрасывается: запоминаем понятную причину
    для интерфейса (`last_error` в /status), иначе кнопка «Синхронизировать»
    ждала бы вечно, а причина была бы только в логах. `since` — перечитать все worklog,
    изменённые с этого момента, вместо курсора последнего прогона (наивное UTC)."""
    global _last_error
    try:
        result = await _run_nightly_sync(since)
    except Exception as exc:
        message = explain_jira_error(exc)
        logger.error("jira_client: синхронизация упала — {} ({!r})", message, exc)
        _last_error = {"at": datetime.utcnow(), "message": message}
        return {"error": message}
    if not result.get("skipped"):
        _last_error = None
    return result


async def _run_nightly_sync(since_override: datetime | None = None) -> dict:
    settings = get_settings()
    if not settings.jira_api_token:
        logger.warning("jira_client: JIRA_API_TOKEN не задан, синхронизация пропущена")
        return {"skipped": True}

    started_at = datetime.utcnow()
    client = JiraClient(settings.jira_base_url, settings.jira_email, settings.jira_api_token)
    try:
        async with AsyncSessionLocal() as db:
            if since_override is not None:
                since = since_override if since_override.tzinfo else since_override.replace(tzinfo=timezone.utc)
            else:
                since = await _last_sync_cursor(db)
            since_ms = int(since.timestamp() * 1000)

            ids = await client.get_updated_worklog_ids(since_ms)
            if not ids:
                logger.info("jira_client: нет новых/изменённых worklog с {}", since)
                await _record_run(db, started_at, touched=0, success=0, errors=0, payroll=None)
                await _backfill_summaries_safe(db, client)
                return {"touched": 0, "reconciled": await _reconcile_safe(db, client)}

            worklogs = await client.get_worklogs(ids)
            employees_by_email = await _employees_by_email(db)

            touched: set[tuple] = set()
            for w in worklogs:
                author_email = (w.get("author") or {}).get("emailAddress")
                if not author_email:
                    continue
                employee = employees_by_email.get(author_email.lower())
                if not employee:
                    continue
                started = datetime.fromisoformat(w["started"][:19]).date()
                period = started.replace(day=1)
                touched.add((employee.id, employee.email, w["issueId"], period))

            # Каждая задача читается из Jira один раз и параллельно, а не заново для
            # каждой пары (сотрудник, период). Запись в БД — последовательно: сессия
            # SQLAlchemy не рассчитана на конкурентное использование.
            by_issue: dict[str, list[tuple]] = defaultdict(list)
            for employee_id, employee_email, issue_id, period in touched:
                by_issue[issue_id].append((employee_id, employee_email, period))

            fetched = await client.fetch_issues_concurrently(list(by_issue), with_issue=True)

            success, errors = 0, 0
            for issue_id, triples in by_issue.items():
                result = fetched[issue_id]
                if isinstance(result, Exception):
                    logger.error("jira_client: не удалось прочитать issue={}: {}", issue_id, result)
                    errors += len(triples)
                    continue
                issue, entries = result
                try:
                    issue_key = issue["key"]
                    project_key = issue["fields"]["project"]["key"]
                except (KeyError, TypeError) as exc:
                    logger.error("jira_client: неожиданный ответ по issue={}: {}", issue_id, exc)
                    errors += len(triples)
                    continue

                for employee_id, employee_email, period in triples:
                    try:
                        daily_hours = daily_hours_from_entries(entries, employee_email, period, _month_end(period))
                        total_hours = round(sum(daily_hours.values()), 4)
                        await _upsert_worklog_sync(
                            db, employee_id, issue_key, project_key, period, total_hours,
                            issue_summary=issue["fields"].get("summary"),
                        )
                        for work_date, hrs in daily_hours.items():
                            await _upsert_worklog_daily(db, employee_id, issue_key, project_key, work_date, hrs)
                        success += 1
                    except Exception as exc:
                        logger.error(
                            "jira_client: ошибка агрегации issue={} employee={}: {}", issue_id, employee_id, exc
                        )
                        errors += 1

            await db.commit()
            logger.info(
                "jira_client: синхронизация завершена — {} записей обновлено, {} ошибок", success, errors
            )

            from app.services.payroll_sync import sync_hours_to_payroll

            employee_ids = {t[0] for t in touched}
            periods = {t[3] for t in touched}
            payroll_result = await sync_hours_to_payroll(db, employee_ids, periods)
            await db.commit()
            logger.info("jira_client: свод в payroll_entries — {}", payroll_result)

            await _record_run(db, started_at, touched=len(touched), success=success, errors=errors, payroll=payroll_result)
            await _backfill_summaries_safe(db, client)
            reconciled = await _reconcile_safe(db, client)

            return {"touched": len(touched), "success": success, "errors": errors, "payroll": payroll_result,
                    "reconciled": reconciled}
    finally:
        await client.aclose()

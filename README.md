# AgencyLedger — система управленческого учёта, ФОТ и P&L для IT-агентств

![Обзор интерфейса AgencyLedger](docs/preview.svg)

Веб-приложение управленческого учёта для аутстафф- и аутсорс-команд: штатное расписание с историей ставок (SCD Type 2), расчёт начислений и налогов по формам занятости (ИП / СЗ / ТК / ГПХ), выпуск и согласование платёжных ведомостей с выгрузкой в Excel/PDF/CSV, синхронизация рабочих часов, карточек специалистов и счетов из **Jira REST API v3**, а также сверка проектной маржинальности и P&L компании с **Google Sheets**.

---

## Ключевые возможности

- **Штатное расписание и начисления (SCD-2):** версионность ставок (почасовая / оклад) и форм занятости во времени, учёт авансов, премий, депремирования, KPI и отсутствий (отпуска, больничные, отгулы).
- **Платёжные ведомости и реестры:** жизненный цикл `черновик → утверждена → оплачена`, заморозка сумм при утверждении, экспорт печатных PDF-ведомостей (A4, кириллица), многолистовых `.xlsx` с формулами и проверкой данных, а также `.csv`.
- **Интеграция с Jira (без платных плагинов тайм-трекинга):**
  - параллельная выгрузка нативных `worklog` с курсором синхронизации, дневной сеткой («сотрудник × день») и автоматической сверкой удалённых/изменённых записей;
  - автопривязка сотрудников к карточкам Jira с учётом транслитерации и нечёткого сопоставления ФИО / email;
  - синхронизация выставленных счетов и контроль дебиторской задолженности.
- **Выручка и P&L (Google Sheets + ручной импорт `.xlsx`/`.csv`):** витрины «Аутстафф», «Аутсорс» (таблицы проектов с подсветкой расхождений против часов в Jira) и «P&L компании» со сверкой ФОТ по отделам.
- **Встроенный демо-режим:** переключение в боковой панели или команда `python -m app.demo_seed` мгновенно наполняют систему синтетическими сотрудниками, ставками, начислениями и ведомостями за 3 месяца без подключения внешних API.
- **Автономная RBAC-авторизация и мониторинг фоновых джобов:** собственные JWT-токены (`admin`, `accountant`), помодульное управление ночным планировщиком (`APScheduler`) и система баннерных/SMTP-оповещений о сбоях синхронизации.

---

## Технологический стек

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2.0 (asyncpg), Alembic, PostgreSQL 16, APScheduler, HTTPX, ReportLab, OpenPyXL
- **Frontend:** React 18, Vite, Tailwind CSS, TanStack Query, Zustand, React Router
- **Тестирование и инфра:** Pytest, Vitest, Docker Compose, Nginx, GitHub Actions CI

---

## Быстрый запуск через Docker Compose

```bash
cp .env.example .env
# Задайте DB_PASSWORD, JWT_SECRET_KEY и (опционально) ADMIN_EMAIL / ADMIN_PASSWORD
docker compose up -d --build
```

Приложение будет доступно по адресу `http://localhost:18081`.
Для наполнения демо-данными выполните:

```bash
docker compose exec backend python -m app.demo_seed
```

---

## Локальная разработка

**Бэкенд:**

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env        # укажите DATABASE_URL и JWT_SECRET_KEY
alembic upgrade head
uvicorn app.main:app --reload
```

**Фронтенд:**

```bash
cd frontend
npm install
cp .env.example .env        # опционально
npm run dev
```

---

## Запуск тестов

```bash
# Backend (чистые модульные тесты работают без БД; для API-тестов укажите тестовую Postgres с "test" в имени БД)
pip install -r requirements.txt -r requirements-dev.txt
pytest

# Frontend (unit-тесты и проверка production-сборки)
cd frontend
npm test
npm run build
```

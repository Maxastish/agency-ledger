"""SQLAlchemy ORM-модели — отображение на таблицы из alembic/versions/001_initial.py."""

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(Text, nullable=False)
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class Employee(Base):
    __tablename__ = "employees"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str | None] = mapped_column(Text, unique=True, nullable=True)
    department: Mapped[str | None] = mapped_column(String(128), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # привязка к карточкам Jira (024): «Сотрудник» (STAFF) и Developer; auto — подобрано, manual — выбрано человеком
    jira_staff_key: Mapped[str | None] = mapped_column(String(40), nullable=True)
    jira_developer_key: Mapped[str | None] = mapped_column(String(40), nullable=True)
    jira_developer_keys: Mapped[list | None] = mapped_column(JSONB, nullable=True)  # все карточки Developer человека — по одной на проект (027)
    jira_link_source: Mapped[str | None] = mapped_column(String(10), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class EmploymentPeriod(Base):
    __tablename__ = "employment_periods"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    employee_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("employees.id"), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    employment_type: Mapped[str] = mapped_column(String(32), nullable=False)
    rate_type: Mapped[str] = mapped_column(String(16), nullable=False)
    rate_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    rate_currency: Mapped[str] = mapped_column(String(8), nullable=False, default="RUB")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class TaxRule(Base):
    __tablename__ = "tax_rules"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    employment_type: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    tax_rate_pct: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class PayrollEntry(Base):
    __tablename__ = "payroll_entries"
    __table_args__ = (UniqueConstraint("employee_id", "period", name="uq_payroll_entries_employee_period"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    employee_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("employees.id"), nullable=False)
    period: Mapped[date] = mapped_column(Date, nullable=False)
    base_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    advance_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    bonus_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    penalty_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    hours_worked: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    gross_amount: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    net_amount: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="manual")
    # КПИ — доп. цель за период, задаётся хотя бы текстом + отметка
    # выполнено/не выполнено (просьба директора 23.09.2026). Премия/
    # депремирование получили ту же пару полей по отдельности — это не
    # обязательно то же самое, что КПИ (премию можно дать и без формального
    # КПИ), см. CLAUDE.md.
    kpi_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    kpi_status: Mapped[str | None] = mapped_column(String(16), nullable=True)  # done | not_done | null
    bonus_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    bonus_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    penalty_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    penalty_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class JiraWorklogSync(Base):
    __tablename__ = "jira_worklog_sync"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    employee_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("employees.id"), nullable=False)
    jira_issue_key: Mapped[str] = mapped_column(Text, nullable=False)
    jira_project_key: Mapped[str] = mapped_column(Text, nullable=False)
    period: Mapped[date] = mapped_column(Date, nullable=False)
    hours: Mapped[float] = mapped_column(Numeric(10, 4), nullable=False)
    issue_summary: Mapped[str | None] = mapped_column(Text)  # название задачи (018)
    synced_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class JiraWorklogDaily(Base):
    """Дневная разбивка часов (в отличие от jira_worklog_sync — там агрегат
    за месяц). Та же информация, что и в Jira API, просто не схлопывается в
    одно число при синке — для грида «сотрудник × день» на странице «Часы
    из Jira»."""

    __tablename__ = "jira_worklog_daily"
    __table_args__ = (
        Index("ix_jira_worklog_daily_employee_date", "employee_id", "work_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    employee_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("employees.id"), nullable=False)
    jira_issue_key: Mapped[str] = mapped_column(Text, nullable=False)
    jira_project_key: Mapped[str] = mapped_column(Text, nullable=False)
    work_date: Mapped[date] = mapped_column(Date, nullable=False)
    hours: Mapped[float] = mapped_column(Numeric(8, 4), nullable=False)
    synced_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class JiraSyncRun(Base):
    """Итог одного прогона run_nightly_sync — чтобы показать в UI, а не
    только в логах сервера (см. GET /api/jira-sync/status → last_run)."""

    __tablename__ = "jira_sync_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    finished_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    touched: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    success: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    errors: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    payroll_created: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    payroll_updated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    payroll_skipped: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class OutstaffPnlSnapshot(Base):
    """
    Зеркало вкладки PnL_<год> таблицы "Аутстафф Основная" — построчно
    по специалисту/проекту/месяцу. SCD-2: valid_to IS NULL — текущая версия
    строки, закрытые версии — история изменений (сама таблица истории не
    хранит). dedup_seq — тай-брейкер при двух строках с одинаковым
    натуральным ключом в одном прогоне синхронизации, см. sheets_client.py.
    """

    __tablename__ = "outstaff_pnl_snapshots"
    __table_args__ = (
        Index(
            "ix_outstaff_pnl_natural_key",
            "period", "specialist_name", "project", "stack", "dedup_seq",
        ),
        Index(
            "ix_outstaff_pnl_current", "period",
            postgresql_where=text("valid_to IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    period: Mapped[date] = mapped_column(Date, nullable=False)
    specialist_name: Mapped[str] = mapped_column(Text, nullable=False)
    project: Mapped[str] = mapped_column(Text, nullable=False)
    stack: Mapped[str] = mapped_column(Text, nullable=False)
    dedup_seq: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    manager_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    client_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    purchase_rate: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    sale_rate: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    # БМП/ОП/Факт — три параллельных блока в источнике (план/операционный
    # план/факт), каждый со своими часами/доходом/доп.затратами/расходом.
    bmp_hours: Mapped[float | None] = mapped_column(Numeric(8, 2), nullable=True)
    bmp_revenue: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    bmp_extra_costs: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    bmp_expense: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    op_hours: Mapped[float | None] = mapped_column(Numeric(8, 2), nullable=True)
    op_revenue: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    op_extra_costs: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    op_expense: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    fact_hours: Mapped[float | None] = mapped_column(Numeric(8, 2), nullable=True)
    fact_revenue: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    fact_extra_costs: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    fact_expense: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    bmp_margin: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    bmp_margin_pct: Mapped[float | None] = mapped_column(Numeric(7, 2), nullable=True)
    op_margin: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    op_margin_pct: Mapped[float | None] = mapped_column(Numeric(7, 2), nullable=True)
    fact_margin: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    fact_margin_pct: Mapped[float | None] = mapped_column(Numeric(7, 2), nullable=True)
    source_tab: Mapped[str] = mapped_column(Text, nullable=False)
    source_row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    parse_warnings: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    valid_from: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class CompanyPnlSnapshot(Base):
    """
    Зеркало вкладки вида "Август_26" таблицы "PNL тест" — компактный
    P&L-дашборд компании целиком (не построчно по специалисту/клиенту, как
    у OutstaffPnlSnapshot/OutsourceBudgetSnapshot). Один месяц = одна
    вкладка (следующая — "Сентябрь_26" и т.д., см. current_company_pnl_tab
    в sheets_client.py).

    Формат источника — не таблица с фиксированными колонками-метриками, а
    список секций (Аутстафф / Проектная деятельность / Накладные компании
    и т.д.), в каждой — строки-метрики (Доход, Прямые расходы, Валовая
    прибыль...) с БМП/ОПП/Факт. Поэтому здесь "длинный" формат: одна строка
    снапшота = одна метрика одной секции одного периода, а не колонка на
    метрику — так не нужна миграция схемы, если бухгалтер добавит/уберёт
    строку метрики. Колонки "Дельта" (Руб/%) сознательно не переносятся —
    не входит в задачу.

    Правый блок листа (итог до "ЧП", колонки K-N) — отдельная справочная
    таблица за СВОЙ период, не за месяц вкладки (подтверждено вживую
    23.09.2026: в шапке K2 — "дек.-25" у вкладки "Август_26"). Мирролится
    тоже, но со своим period, взятым из K2 (см. parse_company_pnl), а не из
    имени вкладки — иначе период был бы фальсифицирован. У блока нет секций
    в источнике — используется собственная метка
    `COMPANY_PNL_SUMMARY_SECTION = "Компания (справка)"` (структурная метка
    для natural_key, не выдуманное значение метрики).
    """

    __tablename__ = "company_pnl_snapshots"
    __table_args__ = (
        Index(
            "ix_company_pnl_natural_key",
            "period", "section", "metric_label", "dedup_seq",
        ),
        Index(
            "ix_company_pnl_current", "period",
            postgresql_where=text("valid_to IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    period: Mapped[date] = mapped_column(Date, nullable=False)
    section: Mapped[str] = mapped_column(Text, nullable=False)
    metric_label: Mapped[str] = mapped_column(Text, nullable=False)
    dedup_seq: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    bmp: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    opp: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    fact: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    source_tab: Mapped[str] = mapped_column(Text, nullable=False)
    source_row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    parse_warnings: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    valid_from: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class OutsourceBudgetSnapshot(Base):
    """
    Зеркало вкладки PnL таблицы "Бюджет Аутсорса" — построчно по
    клиенту/работе/месяцу. Та вкладка хранит только текущий месяц (бухгалтер
    переиспользует её из месяца в месяц), поэтому эта таблица — единственное
    место, где сохраняется история прошлых периодов. SCD-2, см.
    OutstaffPnlSnapshot и sheets_client.py.
    """

    __tablename__ = "outsource_budget_snapshots"
    __table_args__ = (
        Index(
            "ix_outsource_budget_natural_key",
            "period", "client_name", "work_name", "dedup_seq",
        ),
        Index(
            "ix_outsource_budget_current", "period",
            postgresql_where=text("valid_to IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    period: Mapped[date] = mapped_column(Date, nullable=False)
    client_name: Mapped[str] = mapped_column(Text, nullable=False)
    work_name: Mapped[str] = mapped_column(Text, nullable=False)
    dedup_seq: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    date_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    date_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    bmp_income: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    bmp_expense: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    op_income: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    op_expense: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    fact_income: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    fact_expense: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    fact_income_agreed: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    bmp_margin: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    bmp_margin_pct: Mapped[float | None] = mapped_column(Numeric(7, 2), nullable=True)
    op_margin: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    op_margin_pct: Mapped[float | None] = mapped_column(Numeric(7, 2), nullable=True)
    fact_margin: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    fact_margin_pct: Mapped[float | None] = mapped_column(Numeric(7, 2), nullable=True)
    source_row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    parse_warnings: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    valid_from: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class ServiceBudgetSnapshot(Base):
    """
    Зеркало таблицы "Бюджет сервисов" — регулярные платежи поставщикам
    сервисов (подписки, хостинг и т.п.), один лист на месяц (вкладка вида
    "Октябрь 2026"). Период берётся из имени вкладки, а не из строк листа.
    SCD-2, см. OutstaffPnlSnapshot.
    """

    __tablename__ = "service_budget_snapshots"
    __table_args__ = (
        Index(
            "ix_service_budget_natural_key",
            "period", "service_name", "description", "dedup_seq",
        ),
        Index(
            "ix_service_budget_current", "period",
            postgresql_where=text("valid_to IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    period: Mapped[date] = mapped_column(Date, nullable=False)
    service_name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    dedup_seq: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    currency: Mapped[str | None] = mapped_column(Text, nullable=True)
    unit_price: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    quantity: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    amount_rub: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    fx_rate: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    amount_to_pay: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    payment_source: Mapped[str | None] = mapped_column(Text, nullable=True)
    payment_status: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    parse_warnings: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    valid_from: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class SyncSetting(Base):
    """Настройки автосинхронизации по модулям (013). Строки заведены миграцией,
    автосинк по умолчанию выключен — включается в самом модуле."""

    __tablename__ = "sync_settings"

    module: Mapped[str] = mapped_column(String(40), primary_key=True)
    auto_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class OutsourceProjectRow(Base):
    """Строка таблицы проекта («Аутсорс», вкладка клиента) — зеркало с правкой (014).

    Входы (ставки, часы, прочие расходы, «согласовано») хранятся; рубли и результат
    считаются на лету (см. app/services/outsource_projects.py). `edited_fields` —
    поля, изменённые у нас: синк их не перезаписывает, `sheet_values` — последний
    снимок значений таблицы для показа расхождений."""

    __tablename__ = "outsource_project_rows"
    __table_args__ = (
        UniqueConstraint("tab_gid", "row_key", name="uq_outsource_project_rows_tab_key"),
        Index("ix_outsource_project_rows_tab", "tab_gid", "period_label"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tab_gid: Mapped[int] = mapped_column(Integer, nullable=False)
    tab_title: Mapped[str] = mapped_column(Text, nullable=False)
    period_label: Mapped[str] = mapped_column(Text, nullable=False, default="")
    row_key: Mapped[str] = mapped_column(Text, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    person_name: Mapped[str | None] = mapped_column(Text)
    role: Mapped[str | None] = mapped_column(Text)
    client_rate: Mapped[float | None] = mapped_column(Numeric(18, 6))
    cost_rate: Mapped[float | None] = mapped_column(Numeric(18, 6))
    bmp_income_hours: Mapped[float | None] = mapped_column(Numeric(18, 6))
    bmp_expense_hours: Mapped[float | None] = mapped_column(Numeric(18, 6))
    op_income_hours: Mapped[float | None] = mapped_column(Numeric(18, 6))
    op_expense_hours: Mapped[float | None] = mapped_column(Numeric(18, 6))
    fact_income_hours: Mapped[float | None] = mapped_column(Numeric(18, 6))
    fact_expense_hours: Mapped[float | None] = mapped_column(Numeric(18, 6))
    other_expenses: Mapped[float | None] = mapped_column(Numeric(18, 6))
    agreed_income_hours: Mapped[float | None] = mapped_column(Numeric(18, 6))
    agreed_income_rub: Mapped[float | None] = mapped_column(Numeric(18, 6))

    sheet_values: Mapped[dict | None] = mapped_column(JSONB)
    edited_fields: Mapped[list | None] = mapped_column(JSONB)
    acked_values: Mapped[dict | None] = mapped_column(JSONB)
    parse_warnings: Mapped[list | None] = mapped_column(JSONB)
    sheet_cols: Mapped[dict | None] = mapped_column(JSONB)  # поле -> номер колонки листа (с 0), для ссылок «посмотреть в таблице» (026)
    missing_in_sheet: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    employee_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("employees.id", ondelete="SET NULL"), nullable=True
    )  # сотрудник, чьи часы из Jira идут в эту строку (017)
    employee_link_source: Mapped[str | None] = mapped_column(String(10))  # auto | manual

    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class OutsourceProjectRowHistory(Base):
    """История пяти левых колонок строки проекта: ФИО, роль, ставка клиента, себес
    (месяц — в `period_label`). Пишется и при синке (`changed_by = 'sync'`), и при правке."""

    __tablename__ = "outsource_project_row_history"
    __table_args__ = (Index("ix_outsource_project_row_history_row", "row_id", "changed_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    row_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outsource_project_rows.id", ondelete="CASCADE"), nullable=False
    )
    changed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    changed_by: Mapped[str] = mapped_column(Text, nullable=False)
    field: Mapped[str] = mapped_column(String(40), nullable=False)
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    period_label: Mapped[str | None] = mapped_column(Text)


class JiraInvoice(Base):
    """Счёт (задача типа Invoice в Jira, проект DOC) — текущее состояние + история
    статусов (016). Клиент выводится из названия договора-родителя, сумма — из
    «Invoice Amount (RUB)»; дата оплаты — из истории статусов."""

    __tablename__ = "jira_invoices"
    __table_args__ = (
        Index("ix_jira_invoices_group", "status_group"),
        Index("ix_jira_invoices_client", "client_name"),
    )

    issue_key: Mapped[str] = mapped_column(String(40), primary_key=True)
    issue_id: Mapped[str] = mapped_column(String(40), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(Text, nullable=False)
    status_group: Mapped[str] = mapped_column(String(20), nullable=False)
    amount_rub: Mapped[float | None] = mapped_column(Numeric(16, 2))
    sum_of_invoice: Mapped[float | None] = mapped_column(Numeric(16, 2))
    amount_mismatch: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    contract_type: Mapped[str | None] = mapped_column(Text)
    client_name: Mapped[str | None] = mapped_column(Text)
    client_source: Mapped[str | None] = mapped_column(String(20))
    contract_key: Mapped[str | None] = mapped_column(String(40))
    contract_summary: Mapped[str | None] = mapped_column(Text)
    document_management: Mapped[str | None] = mapped_column(Text)
    created_jira: Mapped[datetime | None] = mapped_column(DateTime)
    updated_jira: Mapped[datetime | None] = mapped_column(DateTime)
    ready_at: Mapped[datetime | None] = mapped_column(DateTime)
    waiting_since: Mapped[datetime | None] = mapped_column(DateTime)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime)
    declined_at: Mapped[datetime | None] = mapped_column(DateTime)
    status_history: Mapped[list | None] = mapped_column(JSONB)
    synced_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class JiraProjectLink(Base):
    """Связь ключа проекта Jira с вкладкой клиента в «Бюджете Аутсорса» (017):
    откуда брать часы для таблицы проекта. Ключ проекта один, вкладка одна; на вкладку
    может указывать несколько ключей (часы суммируются)."""

    __tablename__ = "jira_project_links"

    jira_project_key: Mapped[str] = mapped_column(String(40), primary_key=True)
    tab_gid: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class SyncAlert(Base):
    """Сбой ночной синхронизации модуля (019): баннер админу и письмо. Закрывается
    следующим успешным прогоном модуля или кнопкой «Скрыть»."""

    __tablename__ = "sync_alerts"
    __table_args__ = (Index("ix_sync_alerts_open", "module", "resolved_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    module: Mapped[str] = mapped_column(String(40), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    occurrences: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    emailed_at: Mapped[datetime | None] = mapped_column(DateTime)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)


class JiraDeveloper(Base):
    """Разработчик из Jira (задача типа Developer) со ставкой закупки — источник правды
    по людям и ставкам (020, #38). Один человек может быть в нескольких задачах (проекты)."""

    __tablename__ = "jira_developers"
    __table_args__ = (
        Index("ix_jira_developers_email", "email"),
        Index("ix_jira_developers_status", "status_group"),
    )

    issue_key: Mapped[str] = mapped_column(String(40), primary_key=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status_group: Mapped[str] = mapped_column(String(10), nullable=False, default="done")  # active | done
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str | None] = mapped_column(Text)
    role: Mapped[str | None] = mapped_column(Text)
    cost_by_contract: Mapped[float | None] = mapped_column(Numeric(14, 2))
    currency: Mapped[str | None] = mapped_column(String(10))
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date | None] = mapped_column(Date)
    project_key: Mapped[str | None] = mapped_column(String(40))
    project_name: Mapped[str | None] = mapped_column(Text)
    assignee_name: Mapped[str | None] = mapped_column(Text)
    created_jira: Mapped[datetime | None] = mapped_column(DateTime)
    updated_jira: Mapped[datetime | None] = mapped_column(DateTime)
    synced_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class EmployeeAbsence(Base):
    """Отсутствие сотрудника (отпуск / отгул / больничный). Ведётся вручную: в Jira
    даты отсутствий не структурированы (разведка #25). `jira_issue_key` — задел под
    сопоставление с задачей STAFF/KDP."""

    __tablename__ = "employee_absences"
    __table_args__ = (Index("ix_employee_absences_employee", "employee_id", "date_from"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    employee_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("employees.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # vacation | day_off | sick
    date_from: Mapped[date] = mapped_column(Date, nullable=False)
    date_to: Mapped[date] = mapped_column(Date, nullable=False)
    comment: Mapped[str | None] = mapped_column(Text)
    jira_issue_key: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class JiraStaff(Base):
    """Сотрудник из Jira (задача типа «Сотрудник», проект STAFF): должность, отдел, формат
    договора, ставка (#42). Ставка в Jira — текст без единиц («1 500», «100 000»)."""

    __tablename__ = "jira_staff"
    __table_args__ = (Index("ix_jira_staff_status", "status_group"),)

    issue_key: Mapped[str] = mapped_column(String(40), primary_key=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status_group: Mapped[str] = mapped_column(String(12), nullable=False, default="dismissed")  # working | dismissed
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str | None] = mapped_column(Text)
    position: Mapped[str | None] = mapped_column(Text)
    department: Mapped[str | None] = mapped_column(Text)
    contract_format: Mapped[str | None] = mapped_column(Text)
    rate_raw: Mapped[str | None] = mapped_column(Text)
    rate_amount: Mapped[float | None] = mapped_column(Numeric(14, 2))
    rate_unit: Mapped[str | None] = mapped_column(String(8))  # hour | month — по величине, не из Jira
    payment_date: Mapped[str | None] = mapped_column(Text)
    manager_name: Mapped[str | None] = mapped_column(Text)
    created_jira: Mapped[datetime | None] = mapped_column(DateTime)
    updated_jira: Mapped[datetime | None] = mapped_column(DateTime)
    synced_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class PayrollStatement(Base):
    """Ведомость на выплату за период (028): снимок начислений по виду (месяц / аванс / зарплата-остаток)
    и форме занятости. Жизненный цикл: draft → approved (утверждена директором, суммы заморожены) → paid."""

    __tablename__ = "payroll_statements"
    __table_args__ = (
        Index(
            "uq_payroll_statements_scope", "period", "kind", text("coalesce(employment_type, 'all')"), unique=True
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    period: Mapped[date] = mapped_column(Date, nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)  # month | advance | salary
    employment_type: Mapped[str | None] = mapped_column(String(32), nullable=True)  # None — все формы
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="draft")  # draft | approved | paid
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    refreshed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    approved_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    paid_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    paid_date: Mapped[date | None] = mapped_column(Date, nullable=True)  # дата выплаты, как указал пользователь


class PayrollStatementLine(Base):
    """Строка ведомости — копия суммы начисления на момент формирования/обновления."""

    __tablename__ = "payroll_statement_lines"
    __table_args__ = (Index("ix_payroll_statement_lines_statement", "statement_id"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    statement_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("payroll_statements.id", ondelete="CASCADE"), nullable=False
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("employees.id"), nullable=False)
    entry_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str | None] = mapped_column(Text, nullable=True)
    employment_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    hours: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    base_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    bonus_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    penalty_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    gross_amount: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    net_amount: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    advance_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    to_pay: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    # поля реестра платежей (029) — заполняет бухгалтер; пустое = значение по умолчанию (см. payment_register)
    legal_entity: Mapped[str | None] = mapped_column(Text, nullable=True)       # ООО / ИП / -
    source: Mapped[str | None] = mapped_column(Text, nullable=True)             # СС / ВКЛ
    platform: Mapped[str | None] = mapped_column(Text, nullable=True)           # Консоль / -
    payment_type: Mapped[str | None] = mapped_column(Text, nullable=True)       # Оклад / Бонусы / Тестовое
    cooperation_type: Mapped[str | None] = mapped_column(Text, nullable=True)   # вместо выведенного из формы занятости
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    docs_url: Mapped[str | None] = mapped_column(Text, nullable=True)

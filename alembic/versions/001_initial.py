"""001 — сотрудники, версионность ставок, начисления, налоги, синхронизация Jira

Revision ID: 001
Revises:
Create Date: 2026-08-31
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "employees",
        sa.Column("id", UUID(as_uuid=True), nullable=False, server_default=sa.text("gen_random_uuid()")),
        sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=True, unique=True),  # для сопоставления с Jira worklog author
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("NOW()")),
        sa.PrimaryKeyConstraint("id"),
    )

    # SCD-2: версии ставки/формы занятости во времени. effective_to IS NULL = текущая версия.
    op.create_table(
        "employment_periods",
        sa.Column("id", UUID(as_uuid=True), nullable=False, server_default=sa.text("gen_random_uuid()")),
        sa.Column("employee_id", UUID(as_uuid=True), sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("employment_type", sa.String(32), nullable=False),  # ip / self_employed / labor_contract / gph
        sa.Column("rate_type", sa.String(16), nullable=False),  # hourly / monthly
        sa.Column("rate_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("rate_currency", sa.String(8), nullable=False, server_default="RUB"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("NOW()")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_employment_periods_employee", "employment_periods", ["employee_id"])

    # employment_type -> ставка налога. Заполняется бухгалтером в интерфейсе,
    # не хардкодим проценты в коде (см. план — ставки могут отличаться/меняться).
    op.create_table(
        "tax_rules",
        sa.Column("id", UUID(as_uuid=True), nullable=False, server_default=sa.text("gen_random_uuid()")),
        sa.Column("employment_type", sa.String(32), nullable=False, unique=True),
        sa.Column("tax_rate_pct", sa.Numeric(5, 2), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("NOW()")),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "payroll_entries",
        sa.Column("id", UUID(as_uuid=True), nullable=False, server_default=sa.text("gen_random_uuid()")),
        sa.Column("employee_id", UUID(as_uuid=True), sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("period", sa.Date(), nullable=False),  # первое число месяца начисления
        sa.Column("base_amount", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("advance_amount", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("bonus_amount", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("penalty_amount", sa.Numeric(14, 2), nullable=False, server_default="0"),  # депремирование
        sa.Column("hours_worked", sa.Numeric(8, 2), nullable=True),  # для почасовых, из Jira
        sa.Column("gross_amount", sa.Numeric(14, 2), nullable=True),
        sa.Column("net_amount", sa.Numeric(14, 2), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),  # draft / confirmed
        sa.Column("source", sa.String(16), nullable=False, server_default="manual"),  # manual / jira
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("NOW()")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("NOW()")),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("employee_id", "period", name="uq_payroll_entries_employee_period"),
    )

    # Сырые агрегаты из Jira до свода в payroll_entries.hours_worked — для
    # прозрачности и пересчёта, если сопоставление/период поменяются.
    op.create_table(
        "jira_worklog_sync",
        sa.Column("id", UUID(as_uuid=True), nullable=False, server_default=sa.text("gen_random_uuid()")),
        sa.Column("employee_id", UUID(as_uuid=True), sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("jira_issue_key", sa.Text(), nullable=False),
        sa.Column("jira_project_key", sa.Text(), nullable=False),
        sa.Column("period", sa.Date(), nullable=False),
        sa.Column("hours", sa.Numeric(8, 2), nullable=False),
        sa.Column("synced_at", sa.DateTime(), nullable=False, server_default=sa.text("NOW()")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_jira_worklog_sync_employee_period", "jira_worklog_sync", ["employee_id", "period"])


def downgrade():
    op.drop_table("jira_worklog_sync")
    op.drop_table("payroll_entries")
    op.drop_table("tax_rules")
    op.drop_index("ix_employment_periods_employee", "employment_periods")
    op.drop_table("employment_periods")
    op.drop_table("employees")

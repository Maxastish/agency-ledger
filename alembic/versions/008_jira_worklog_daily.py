"""008 — таблица jira_worklog_daily: дневная разбивка часов из Jira (в
дополнение к помесячному агрегату в jira_worklog_sync) — для грида
«сотрудник × день» на странице «Часы из Jira».

Revision ID: 008
Revises: 007
Create Date: 2026-09-14
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "008"
down_revision = "007"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "jira_worklog_daily",
        sa.Column("id", UUID(as_uuid=True), nullable=False, server_default=sa.text("gen_random_uuid()")),
        sa.Column("employee_id", UUID(as_uuid=True), sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("jira_issue_key", sa.Text(), nullable=False),
        sa.Column("jira_project_key", sa.Text(), nullable=False),
        sa.Column("work_date", sa.Date(), nullable=False),
        sa.Column("hours", sa.Numeric(6, 2), nullable=False),
        sa.Column("synced_at", sa.DateTime(), nullable=False, server_default=sa.text("NOW()")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_jira_worklog_daily_employee_date", "jira_worklog_daily", ["employee_id", "work_date"]
    )


def downgrade():
    op.drop_index("ix_jira_worklog_daily_employee_date", "jira_worklog_daily")
    op.drop_table("jira_worklog_daily")

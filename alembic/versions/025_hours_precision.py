"""025 — точность часов до секунд (как в Jira, часы:минуты)

Revision ID: 025
Revises: 024
Create Date: 2026-10-16
"""
from alembic import op
import sqlalchemy as sa

revision = "025"
down_revision = "024"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column("jira_worklog_sync", "hours", type_=sa.Numeric(10, 4), existing_nullable=False)
    op.alter_column("jira_worklog_daily", "hours", type_=sa.Numeric(8, 4), existing_nullable=False)
    op.alter_column("payroll_entries", "hours_worked", type_=sa.Numeric(10, 4), existing_nullable=True)


def downgrade():
    op.alter_column("payroll_entries", "hours_worked", type_=sa.Numeric(8, 2), existing_nullable=True)
    op.alter_column("jira_worklog_daily", "hours", type_=sa.Numeric(6, 2), existing_nullable=False)
    op.alter_column("jira_worklog_sync", "hours", type_=sa.Numeric(10, 2), existing_nullable=False)

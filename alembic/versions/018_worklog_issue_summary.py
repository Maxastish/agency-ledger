"""018 — название задачи Jira рядом с ключом в детализации часов

Revision ID: 018
Revises: 017
Create Date: 2026-10-15
"""
from alembic import op
import sqlalchemy as sa

revision = "018"
down_revision = "017"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("jira_worklog_sync", sa.Column("issue_summary", sa.Text(), nullable=True))


def downgrade():
    op.drop_column("jira_worklog_sync", "issue_summary")

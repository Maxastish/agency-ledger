"""020 — разработчики и ставки из Jira (задачи типа Developer)

Revision ID: 020
Revises: 019
Create Date: 2026-10-15
"""
from alembic import op
import sqlalchemy as sa

revision = "020"
down_revision = "019"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "jira_developers",
        sa.Column("issue_key", sa.String(40), primary_key=True),
        sa.Column("status", sa.Text(), nullable=False, server_default=""),
        sa.Column("status_group", sa.String(10), nullable=False, server_default="done"),
        sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column("role", sa.Text(), nullable=True),
        sa.Column("cost_by_contract", sa.Numeric(14, 2), nullable=True),
        sa.Column("currency", sa.String(10), nullable=True),
        sa.Column("period_start", sa.Date(), nullable=True),
        sa.Column("period_end", sa.Date(), nullable=True),
        sa.Column("project_key", sa.String(40), nullable=True),
        sa.Column("project_name", sa.Text(), nullable=True),
        sa.Column("assignee_name", sa.Text(), nullable=True),
        sa.Column("created_jira", sa.DateTime(), nullable=True),
        sa.Column("updated_jira", sa.DateTime(), nullable=True),
        sa.Column("synced_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_jira_developers_email", "jira_developers", ["email"])
    op.create_index("ix_jira_developers_status", "jira_developers", ["status_group"])
    # автосинк модуля — выключен, как у остальных
    op.execute("INSERT INTO sync_settings (module, auto_enabled) VALUES ('jira_developers', false) ON CONFLICT DO NOTHING")


def downgrade():
    op.execute("DELETE FROM sync_settings WHERE module = 'jira_developers'")
    op.drop_table("jira_developers")

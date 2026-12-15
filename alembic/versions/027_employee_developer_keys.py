"""027 — у сотрудника несколько карточек Developer (по одной на проект)

Revision ID: 027
Revises: 026
Create Date: 2026-10-21
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "027"
down_revision = "026"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("employees", sa.Column("jira_developer_keys", postgresql.JSONB(), nullable=True))
    op.execute(
        "UPDATE employees SET jira_developer_keys = to_jsonb(ARRAY[jira_developer_key]) WHERE jira_developer_key IS NOT NULL"
    )


def downgrade():
    op.drop_column("employees", "jira_developer_keys")

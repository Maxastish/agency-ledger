"""024 — привязка сотрудника к карточкам Jira (Сотрудник / Developer)

Revision ID: 024
Revises: 023
Create Date: 2026-10-16
"""
from alembic import op
import sqlalchemy as sa

revision = "024"
down_revision = "023"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("employees", sa.Column("jira_staff_key", sa.String(40), nullable=True))
    op.add_column("employees", sa.Column("jira_developer_key", sa.String(40), nullable=True))
    op.add_column("employees", sa.Column("jira_link_source", sa.String(10), nullable=True))


def downgrade():
    op.drop_column("employees", "jira_link_source")
    op.drop_column("employees", "jira_developer_key")
    op.drop_column("employees", "jira_staff_key")

"""023 — сотрудники из Jira (карточки «Сотрудник», проект STAFF)

Revision ID: 023
Revises: 021
Create Date: 2026-10-16
"""
from alembic import op
import sqlalchemy as sa

revision = "023"
down_revision = "021"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "jira_staff",
        sa.Column("issue_key", sa.String(40), primary_key=True),
        sa.Column("status", sa.Text(), nullable=False, server_default=""),
        sa.Column("status_group", sa.String(12), nullable=False, server_default="dismissed"),
        sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column("position", sa.Text(), nullable=True),
        sa.Column("department", sa.Text(), nullable=True),
        sa.Column("contract_format", sa.Text(), nullable=True),
        sa.Column("rate_raw", sa.Text(), nullable=True),
        sa.Column("rate_amount", sa.Numeric(14, 2), nullable=True),
        sa.Column("rate_unit", sa.String(8), nullable=True),
        sa.Column("payment_date", sa.Text(), nullable=True),
        sa.Column("manager_name", sa.Text(), nullable=True),
        sa.Column("created_jira", sa.DateTime(), nullable=True),
        sa.Column("updated_jira", sa.DateTime(), nullable=True),
        sa.Column("synced_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_jira_staff_status", "jira_staff", ["status_group"])


def downgrade():
    op.drop_table("jira_staff")

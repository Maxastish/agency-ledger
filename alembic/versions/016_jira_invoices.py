"""016 — счета из Jira (дебиторка) и модуль синхронизации «Счета»

Revision ID: 016
Revises: 015
Create Date: 2026-10-15
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "016"
down_revision = "015"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "jira_invoices",
        sa.Column("issue_key", sa.String(40), primary_key=True),
        sa.Column("issue_id", sa.String(40), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("status_group", sa.String(20), nullable=False),
        sa.Column("amount_rub", sa.Numeric(16, 2), nullable=True),
        sa.Column("sum_of_invoice", sa.Numeric(16, 2), nullable=True),
        sa.Column("amount_mismatch", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("contract_type", sa.Text(), nullable=True),
        sa.Column("client_name", sa.Text(), nullable=True),
        sa.Column("client_source", sa.String(20), nullable=True),
        sa.Column("contract_key", sa.String(40), nullable=True),
        sa.Column("contract_summary", sa.Text(), nullable=True),
        sa.Column("document_management", sa.Text(), nullable=True),
        sa.Column("created_jira", sa.DateTime(), nullable=True),
        sa.Column("updated_jira", sa.DateTime(), nullable=True),
        sa.Column("ready_at", sa.DateTime(), nullable=True),
        sa.Column("waiting_since", sa.DateTime(), nullable=True),
        sa.Column("paid_at", sa.DateTime(), nullable=True),
        sa.Column("declined_at", sa.DateTime(), nullable=True),
        sa.Column("status_history", JSONB(), nullable=True),
        sa.Column("synced_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.Column("first_seen_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_jira_invoices_group", "jira_invoices", ["status_group"])
    op.create_index("ix_jira_invoices_client", "jira_invoices", ["client_name"])
    # автосинк нового модуля — выключен, как у остальных
    op.execute("INSERT INTO sync_settings (module, auto_enabled) VALUES ('invoices', false) ON CONFLICT DO NOTHING")


def downgrade():
    op.execute("DELETE FROM sync_settings WHERE module = 'invoices'")
    op.drop_table("jira_invoices")

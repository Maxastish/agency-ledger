"""013 — настройки автосинхронизации по модулям

Раньше ночные прогоны Jira (02:00) и Google (03:00) были включены всегда.
Теперь автосинк включается отдельно в каждом модуле и по умолчанию выключен.

Revision ID: 013
Revises: 012
Create Date: 2026-10-15
"""
from alembic import op
import sqlalchemy as sa

revision = "013"
down_revision = "012"
branch_labels = None
depends_on = None

MODULES = ("jira_hours", "outstaff", "outsource", "company_pnl")


def upgrade():
    table = op.create_table(
        "sync_settings",
        sa.Column("module", sa.String(40), primary_key=True),
        sa.Column("auto_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
    )
    op.bulk_insert(table, [{"module": m, "auto_enabled": False} for m in MODULES])


def downgrade():
    op.drop_table("sync_settings")

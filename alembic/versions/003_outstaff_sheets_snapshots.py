"""003 — снэпшоты двух Google-таблиц бухгалтера (V2, "Аутстафф-выручка")

Revision ID: 003
Revises: 002
Create Date: 2026-09-04
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "003"
down_revision = "002"
branch_labels = None
depends_on = None


def upgrade():
    # Зеркало вкладки PnL_<год> "Аутстафф Основная" — специалист/проект/месяц.
    # SCD-2: valid_to IS NULL — текущая версия строки, см. app/models.py.
    op.create_table(
        "outstaff_pnl_snapshots",
        sa.Column("id", UUID(as_uuid=True), nullable=False, server_default=sa.text("gen_random_uuid()")),
        sa.Column("period", sa.Date(), nullable=False),
        sa.Column("specialist_name", sa.Text(), nullable=False),
        sa.Column("project", sa.Text(), nullable=False),
        sa.Column("stack", sa.Text(), nullable=False),
        sa.Column("dedup_seq", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("manager_name", sa.Text(), nullable=True),
        sa.Column("client_name", sa.Text(), nullable=True),
        sa.Column("purchase_rate", sa.Numeric(14, 2), nullable=True),
        sa.Column("sale_rate", sa.Numeric(14, 2), nullable=True),
        sa.Column("hours", sa.Numeric(8, 2), nullable=True),
        sa.Column("revenue", sa.Numeric(14, 2), nullable=True),
        sa.Column("source_tab", sa.Text(), nullable=False),
        sa.Column("source_row_number", sa.Integer(), nullable=True),
        sa.Column("parse_warnings", JSONB(), nullable=True),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("valid_from", sa.DateTime(), nullable=False, server_default=sa.text("NOW()")),
        sa.Column("valid_to", sa.DateTime(), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(), nullable=False, server_default=sa.text("NOW()")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("NOW()")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_outstaff_pnl_natural_key",
        "outstaff_pnl_snapshots",
        ["period", "specialist_name", "project", "stack", "dedup_seq"],
    )
    op.create_index(
        "ix_outstaff_pnl_current",
        "outstaff_pnl_snapshots",
        ["period"],
        postgresql_where=sa.text("valid_to IS NULL"),
    )

    # Зеркало вкладки PnL "Бюджет Аутсорса" — клиент/работа/месяц.
    # Эта вкладка в источнике хранит только текущий месяц — история только здесь.
    op.create_table(
        "outsource_budget_snapshots",
        sa.Column("id", UUID(as_uuid=True), nullable=False, server_default=sa.text("gen_random_uuid()")),
        sa.Column("period", sa.Date(), nullable=False),
        sa.Column("client_name", sa.Text(), nullable=False),
        sa.Column("work_name", sa.Text(), nullable=False),
        sa.Column("dedup_seq", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("date_start", sa.Date(), nullable=True),
        sa.Column("date_end", sa.Date(), nullable=True),
        sa.Column("bmp_income", sa.Numeric(14, 2), nullable=True),
        sa.Column("bmp_expense", sa.Numeric(14, 2), nullable=True),
        sa.Column("op_income", sa.Numeric(14, 2), nullable=True),
        sa.Column("op_expense", sa.Numeric(14, 2), nullable=True),
        sa.Column("fact_income", sa.Numeric(14, 2), nullable=True),
        sa.Column("fact_expense", sa.Numeric(14, 2), nullable=True),
        sa.Column("fact_income_agreed", sa.Numeric(14, 2), nullable=True),  # NULL при #REF! в источнике
        sa.Column("bmp_margin", sa.Numeric(14, 2), nullable=True),
        sa.Column("bmp_margin_pct", sa.Numeric(7, 2), nullable=True),
        sa.Column("source_row_number", sa.Integer(), nullable=True),
        sa.Column("parse_warnings", JSONB(), nullable=True),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("valid_from", sa.DateTime(), nullable=False, server_default=sa.text("NOW()")),
        sa.Column("valid_to", sa.DateTime(), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(), nullable=False, server_default=sa.text("NOW()")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("NOW()")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_outsource_budget_natural_key",
        "outsource_budget_snapshots",
        ["period", "client_name", "work_name", "dedup_seq"],
    )
    op.create_index(
        "ix_outsource_budget_current",
        "outsource_budget_snapshots",
        ["period"],
        postgresql_where=sa.text("valid_to IS NULL"),
    )


def downgrade():
    op.drop_index("ix_outsource_budget_current", "outsource_budget_snapshots")
    op.drop_index("ix_outsource_budget_natural_key", "outsource_budget_snapshots")
    op.drop_table("outsource_budget_snapshots")
    op.drop_index("ix_outstaff_pnl_current", "outstaff_pnl_snapshots")
    op.drop_index("ix_outstaff_pnl_natural_key", "outstaff_pnl_snapshots")
    op.drop_table("outstaff_pnl_snapshots")

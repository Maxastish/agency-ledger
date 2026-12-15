"""010 — таблица company_pnl_snapshots: зеркало компактного P&L-дашборда
компании (вкладка вида "Август_26" в таблице "PNL тест") — "длинный"
формат (секция + метрика на строку), не колонка на метрику, см. docstring
модели CompanyPnlSnapshot.

Revision ID: 010
Revises: 009
Create Date: 2026-09-23
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "010"
down_revision = "009"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "company_pnl_snapshots",
        sa.Column("id", UUID(as_uuid=True), nullable=False, server_default=sa.text("gen_random_uuid()")),
        sa.Column("period", sa.Date(), nullable=False),
        sa.Column("section", sa.Text(), nullable=False),
        sa.Column("metric_label", sa.Text(), nullable=False),
        sa.Column("dedup_seq", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("bmp", sa.Numeric(14, 2), nullable=True),
        sa.Column("opp", sa.Numeric(14, 2), nullable=True),
        sa.Column("fact", sa.Numeric(14, 2), nullable=True),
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
        "ix_company_pnl_natural_key",
        "company_pnl_snapshots",
        ["period", "section", "metric_label", "dedup_seq"],
    )
    op.create_index(
        "ix_company_pnl_current",
        "company_pnl_snapshots",
        ["period"],
        postgresql_where=sa.text("valid_to IS NULL"),
    )


def downgrade():
    op.drop_index("ix_company_pnl_current", "company_pnl_snapshots")
    op.drop_index("ix_company_pnl_natural_key", "company_pnl_snapshots")
    op.drop_table("company_pnl_snapshots")

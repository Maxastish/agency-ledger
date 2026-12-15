"""012 — снэпшот "Бюджет сервисов" ("Сервисы"), вторая попытка

Регулярные платежи поставщикам сервисов (подписки, хостинг и т.п.). Таблица
(005) была удалена в 006 как якобы личная таблица директора; 05.10.2026
содержимое проверено вживую (ChatGPT/Atlassian/Claude Code/Selectel, оплата
с ИП/ООО) — корпоративные расходы, возвращаем.

Revision ID: 012
Revises: 011
Create Date: 2026-10-05
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "012"
down_revision = "011"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "service_budget_snapshots",
        sa.Column("id", UUID(as_uuid=True), nullable=False, server_default=sa.text("gen_random_uuid()")),
        sa.Column("period", sa.Date(), nullable=False),
        sa.Column("service_name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("dedup_seq", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("currency", sa.Text(), nullable=True),
        sa.Column("unit_price", sa.Numeric(14, 2), nullable=True),
        sa.Column("quantity", sa.Numeric(10, 2), nullable=True),
        sa.Column("amount_rub", sa.Numeric(14, 2), nullable=True),
        sa.Column("fx_rate", sa.Numeric(10, 4), nullable=True),
        sa.Column("amount_to_pay", sa.Numeric(14, 2), nullable=True),
        sa.Column("payment_source", sa.Text(), nullable=True),
        sa.Column("payment_status", sa.Text(), nullable=True),  # NULL, пока бухгалтер не отметил — не выдумываем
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
        "ix_service_budget_natural_key",
        "service_budget_snapshots",
        ["period", "service_name", "description", "dedup_seq"],
    )
    op.create_index(
        "ix_service_budget_current",
        "service_budget_snapshots",
        ["period"],
        postgresql_where=sa.text("valid_to IS NULL"),
    )


def downgrade():
    op.drop_index("ix_service_budget_current", "service_budget_snapshots")
    op.drop_index("ix_service_budget_natural_key", "service_budget_snapshots")
    op.drop_table("service_budget_snapshots")

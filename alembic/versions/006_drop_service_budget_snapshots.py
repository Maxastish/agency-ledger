"""006 — откат V2.1 "Сервисы/подписки": источник ("Бюджет сервисов")
оказался личной таблицей пользователя, не относящейся к делу компании —
подтверждено пользователем 2026-09-14. Таблица была пустая (0 строк,
реальная синхронизация ни разу не прошла — не было доступа сервис-аккаунта
к чужому файлу), поэтому просто дропаем. 005 не трогаем (уже применена в
проде, менять/удалять применённую миграцию нельзя) — откатываемся новой
миграцией.

Revision ID: 006
Revises: 005
Create Date: 2026-09-14
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "006"
down_revision = "005"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_index("ix_service_budget_current", "service_budget_snapshots")
    op.drop_index("ix_service_budget_natural_key", "service_budget_snapshots")
    op.drop_table("service_budget_snapshots")


def downgrade():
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
        sa.Column("payment_status", sa.Text(), nullable=True),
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

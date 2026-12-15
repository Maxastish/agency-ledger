"""009 — КПИ + обоснование премии/депремирования в payroll_entries.

Просьба директора (23.09.2026): для КПИ — возможность задать цель хотя бы
текстом и отметить выполнено/не выполнено; премия и депремирование должны
получить ту же пару полей (причина + статус), но отдельно от КПИ —
премию можно дать и без формального КПИ.

Revision ID: 009
Revises: 008
Create Date: 2026-09-23
"""
from alembic import op
import sqlalchemy as sa

revision = "009"
down_revision = "008"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("payroll_entries", sa.Column("kpi_text", sa.Text(), nullable=True))
    op.add_column("payroll_entries", sa.Column("kpi_status", sa.String(16), nullable=True))
    op.add_column("payroll_entries", sa.Column("bonus_reason", sa.Text(), nullable=True))
    op.add_column("payroll_entries", sa.Column("bonus_status", sa.String(16), nullable=True))
    op.add_column("payroll_entries", sa.Column("penalty_reason", sa.Text(), nullable=True))
    op.add_column("payroll_entries", sa.Column("penalty_status", sa.String(16), nullable=True))


def downgrade():
    op.drop_column("payroll_entries", "penalty_status")
    op.drop_column("payroll_entries", "penalty_reason")
    op.drop_column("payroll_entries", "bonus_status")
    op.drop_column("payroll_entries", "bonus_reason")
    op.drop_column("payroll_entries", "kpi_status")
    op.drop_column("payroll_entries", "kpi_text")

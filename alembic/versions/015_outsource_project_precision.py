"""015 — точность входов таблицы проекта до 6 знаков, очистка ложной истории

Ставка клиента без НДС вида 1000/1,05 = 952,380952… хранилась как 952,38, и каждый
синк видел «изменение» и писал историю. Входы теперь Numeric(18,6); записи истории,
где старое и новое значения различаются меньше копейки, удаляются как ложные.

Revision ID: 015
Revises: 014
Create Date: 2026-10-15
"""
from alembic import op
import sqlalchemy as sa

revision = "015"
down_revision = "014"
branch_labels = None
depends_on = None

FIELDS = (
    "client_rate", "cost_rate",
    "bmp_income_hours", "bmp_expense_hours",
    "op_income_hours", "op_expense_hours",
    "fact_income_hours", "fact_expense_hours",
    "other_expenses", "agreed_income_hours", "agreed_income_rub",
)


def upgrade():
    for name in FIELDS:
        op.alter_column(
            "outsource_project_rows", name,
            existing_type=sa.Numeric(14, 2), type_=sa.Numeric(18, 6), existing_nullable=True,
        )
    op.execute(
        r"""
        DELETE FROM outsource_project_row_history
        WHERE changed_by = 'sync'
          AND field IN ('client_rate', 'cost_rate')
          AND old_value ~ '^-?[0-9]+(\.[0-9]+)?$'
          AND new_value ~ '^-?[0-9]+(\.[0-9]+)?$'
          AND abs(old_value::numeric - new_value::numeric) < 0.01
        """
    )


def downgrade():
    for name in FIELDS:
        op.alter_column(
            "outsource_project_rows", name,
            existing_type=sa.Numeric(18, 6), type_=sa.Numeric(14, 2), existing_nullable=True,
        )

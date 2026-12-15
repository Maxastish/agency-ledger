"""014 — таблицы проектов («Аутсорс»): строки с правкой и история пяти левых колонок

Revision ID: 014
Revises: 013
Create Date: 2026-10-15
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "014"
down_revision = "013"
branch_labels = None
depends_on = None

NUMERIC_FIELDS = (
    "client_rate", "cost_rate",
    "bmp_income_hours", "bmp_expense_hours",
    "op_income_hours", "op_expense_hours",
    "fact_income_hours", "fact_expense_hours",
    "other_expenses", "agreed_income_hours", "agreed_income_rub",
)


def upgrade():
    columns = [
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("tab_gid", sa.Integer(), nullable=False),
        sa.Column("tab_title", sa.Text(), nullable=False),
        sa.Column("period_label", sa.Text(), nullable=False, server_default=""),
        sa.Column("row_key", sa.Text(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("person_name", sa.Text(), nullable=True),
        sa.Column("role", sa.Text(), nullable=True),
    ]
    columns += [sa.Column(name, sa.Numeric(14, 2), nullable=True) for name in NUMERIC_FIELDS]
    columns += [
        sa.Column("sheet_values", JSONB(), nullable=True),
        sa.Column("edited_fields", JSONB(), nullable=True),
        sa.Column("acked_values", JSONB(), nullable=True),
        sa.Column("parse_warnings", JSONB(), nullable=True),
        sa.Column("missing_in_sheet", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("last_seen_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("tab_gid", "row_key", name="uq_outsource_project_rows_tab_key"),
    ]
    op.create_table("outsource_project_rows", *columns)
    op.create_index("ix_outsource_project_rows_tab", "outsource_project_rows", ["tab_gid", "period_label"])

    op.create_table(
        "outsource_project_row_history",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "row_id", UUID(as_uuid=True),
            sa.ForeignKey("outsource_project_rows.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("changed_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.Column("changed_by", sa.Text(), nullable=False),
        sa.Column("field", sa.String(40), nullable=False),
        sa.Column("old_value", sa.Text(), nullable=True),
        sa.Column("new_value", sa.Text(), nullable=True),
        sa.Column("period_label", sa.Text(), nullable=True),
    )
    op.create_index(
        "ix_outsource_project_row_history_row", "outsource_project_row_history", ["row_id", "changed_at"]
    )


def downgrade():
    op.drop_table("outsource_project_row_history")
    op.drop_table("outsource_project_rows")

"""028 — ведомости на выплату (черновик → утверждена → оплачена)

Revision ID: 028
Revises: 027
Create Date: 2026-10-21
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "028"
down_revision = "027"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "payroll_statements",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("period", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("employment_type", sa.String(32), nullable=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="draft"),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.Column("refreshed_at", sa.DateTime(), nullable=True),
        sa.Column("approved_by", sa.Text(), nullable=True),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("paid_by", sa.Text(), nullable=True),
        sa.Column("paid_at", sa.DateTime(), nullable=True),
        sa.Column("paid_date", sa.Date(), nullable=True),
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_payroll_statements_scope ON payroll_statements (period, kind, coalesce(employment_type, 'all'))"
    )
    op.create_table(
        "payroll_statement_lines",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("statement_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("payroll_statements.id", ondelete="CASCADE"), nullable=False),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("entry_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column("employment_type", sa.String(32), nullable=True),
        sa.Column("hours", sa.Numeric(10, 4), nullable=True),
        sa.Column("base_amount", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("bonus_amount", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("penalty_amount", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("gross_amount", sa.Numeric(14, 2), nullable=True),
        sa.Column("net_amount", sa.Numeric(14, 2), nullable=True),
        sa.Column("advance_amount", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("to_pay", sa.Numeric(14, 2), nullable=False, server_default="0"),
    )
    op.create_index("ix_payroll_statement_lines_statement", "payroll_statement_lines", ["statement_id"])


def downgrade():
    op.drop_table("payroll_statement_lines")
    op.execute("DROP INDEX IF EXISTS uq_payroll_statements_scope")
    op.drop_table("payroll_statements")

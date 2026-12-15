"""007 — таблица jira_sync_runs: итог каждого прогона Jira-синхронизации
(touched/success/errors + свод в payroll_entries created/updated/skipped).

До этого итог прогона был виден только в логах сервера — статус в UI
показывал лишь время последней синхронизации, без результата. См.
GET /api/jira-sync/status → last_run.

Revision ID: 007
Revises: 006
Create Date: 2026-09-14
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "007"
down_revision = "006"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "jira_sync_runs",
        sa.Column("id", UUID(as_uuid=True), nullable=False, server_default=sa.text("gen_random_uuid()")),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=False, server_default=sa.text("NOW()")),
        sa.Column("touched", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("success", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("errors", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("payroll_created", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("payroll_updated", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("payroll_skipped", sa.Integer(), nullable=False, server_default="0"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_jira_sync_runs_finished_at", "jira_sync_runs", ["finished_at"])


def downgrade():
    op.drop_index("ix_jira_sync_runs_finished_at", "jira_sync_runs")
    op.drop_table("jira_sync_runs")

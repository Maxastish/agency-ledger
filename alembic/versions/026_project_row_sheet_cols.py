"""026 — колонки листа у строк таблиц проектов (ссылка «посмотреть в таблице» на ячейку)

Revision ID: 026
Revises: 025
Create Date: 2026-10-20
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "026"
down_revision = "025"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("outsource_project_rows", sa.Column("sheet_cols", postgresql.JSONB(), nullable=True))


def downgrade():
    op.drop_column("outsource_project_rows", "sheet_cols")

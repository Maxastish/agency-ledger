"""029 — поля реестра платежей в строках ведомости (юр. лицо, источник, платформа, вид оплаты, комментарий, ссылка)

Revision ID: 029
Revises: 028
Create Date: 2026-11-24
"""
from alembic import op
import sqlalchemy as sa

revision = "029"
down_revision = "028"
branch_labels = None
depends_on = None

COLUMNS = ("legal_entity", "source", "platform", "payment_type", "cooperation_type", "comment", "docs_url")


def upgrade():
    for name in COLUMNS:
        op.add_column("payroll_statement_lines", sa.Column(name, sa.Text(), nullable=True))


def downgrade():
    for name in reversed(COLUMNS):
        op.drop_column("payroll_statement_lines", name)

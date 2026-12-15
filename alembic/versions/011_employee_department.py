"""011 — отдел сотрудника (employees.department).

Просьба директора (05.10.2026): для сотрудников нужен выбор отдела, в
котором они работают. Список отделов не фиксируется в коде — это свободный
текст, фронт подсказывает уже введённые значения.

Revision ID: 011
Revises: 010
Create Date: 2026-10-05
"""
from alembic import op
import sqlalchemy as sa

revision = "011"
down_revision = "010"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("employees", sa.Column("department", sa.String(128), nullable=True))


def downgrade():
    op.drop_column("employees", "department")

"""017 — часы из Jira в таблицах проектов: привязка сотрудника и соответствие проектов

Revision ID: 017
Revises: 016
Create Date: 2026-10-15
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "017"
down_revision = "016"
branch_labels = None
depends_on = None

# Стартовые демо-связки ключ проекта Jira -> gid вкладки проекта
LINKS = {
    "ALFA": 100001,   # Альфа Ритейл (демо)
    "MEDP": 100002,   # Мед-Плюс (демо)
}


def upgrade():
    op.add_column(
        "outsource_project_rows",
        sa.Column("employee_id", UUID(as_uuid=True), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
    )
    op.add_column("outsource_project_rows", sa.Column("employee_link_source", sa.String(10), nullable=True))
    op.create_index("ix_outsource_project_rows_employee", "outsource_project_rows", ["employee_id"])

    table = op.create_table(
        "jira_project_links",
        sa.Column("jira_project_key", sa.String(40), primary_key=True),
        sa.Column("tab_gid", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
    )
    op.bulk_insert(table, [{"jira_project_key": k, "tab_gid": g} for k, g in LINKS.items()])


def downgrade():
    op.drop_table("jira_project_links")
    op.drop_index("ix_outsource_project_rows_employee", table_name="outsource_project_rows")
    op.drop_column("outsource_project_rows", "employee_link_source")
    op.drop_column("outsource_project_rows", "employee_id")

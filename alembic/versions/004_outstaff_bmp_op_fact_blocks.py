"""004 — БМП/ОП/Факт блоки в outstaff_pnl_snapshots + недостающая маржа в outsource_budget_snapshots

Источники расширились после первого прогона синхронизации в проде:
- "Аутстафф Основная": вместо одной пары "часы/доход" оказалось три
  параллельных блока (БМП/ОП/Факт), каждый со своими часы/доход/доп.затраты/
  расход. Старые колонки hours/revenue были не заполнены (искали заголовок
  не в той строке — двухстрочная шапка), реальных данных не потеряно.
- "Бюджет Аутсорса": добавились "ОП маржа/маржинальность" и
  "Факт маржа/маржинальность" (раньше была только БМП-маржа).

Revision ID: 004
Revises: 003
Create Date: 2026-09-07
"""
from alembic import op
import sqlalchemy as sa

revision = "004"
down_revision = "003"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_column("outstaff_pnl_snapshots", "hours")
    op.drop_column("outstaff_pnl_snapshots", "revenue")

    for prefix in ("bmp", "op", "fact"):
        op.add_column("outstaff_pnl_snapshots", sa.Column(f"{prefix}_hours", sa.Numeric(8, 2), nullable=True))
        op.add_column("outstaff_pnl_snapshots", sa.Column(f"{prefix}_revenue", sa.Numeric(14, 2), nullable=True))
        op.add_column("outstaff_pnl_snapshots", sa.Column(f"{prefix}_extra_costs", sa.Numeric(14, 2), nullable=True))
        op.add_column("outstaff_pnl_snapshots", sa.Column(f"{prefix}_expense", sa.Numeric(14, 2), nullable=True))
        op.add_column("outstaff_pnl_snapshots", sa.Column(f"{prefix}_margin", sa.Numeric(14, 2), nullable=True))
        op.add_column("outstaff_pnl_snapshots", sa.Column(f"{prefix}_margin_pct", sa.Numeric(7, 2), nullable=True))

    for prefix in ("op", "fact"):
        op.add_column("outsource_budget_snapshots", sa.Column(f"{prefix}_margin", sa.Numeric(14, 2), nullable=True))
        op.add_column("outsource_budget_snapshots", sa.Column(f"{prefix}_margin_pct", sa.Numeric(7, 2), nullable=True))


def downgrade():
    for prefix in ("op", "fact"):
        op.drop_column("outsource_budget_snapshots", f"{prefix}_margin_pct")
        op.drop_column("outsource_budget_snapshots", f"{prefix}_margin")

    for prefix in ("bmp", "op", "fact"):
        op.drop_column("outstaff_pnl_snapshots", f"{prefix}_margin_pct")
        op.drop_column("outstaff_pnl_snapshots", f"{prefix}_margin")
        op.drop_column("outstaff_pnl_snapshots", f"{prefix}_expense")
        op.drop_column("outstaff_pnl_snapshots", f"{prefix}_extra_costs")
        op.drop_column("outstaff_pnl_snapshots", f"{prefix}_revenue")
        op.drop_column("outstaff_pnl_snapshots", f"{prefix}_hours")

    op.add_column("outstaff_pnl_snapshots", sa.Column("revenue", sa.Numeric(14, 2), nullable=True))
    op.add_column("outstaff_pnl_snapshots", sa.Column("hours", sa.Numeric(8, 2), nullable=True))

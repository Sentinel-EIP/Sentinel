"""Gilet pare-balles : ce que la limite de perte de la semaine retient (docs/API.md, 5.1 et 5.2).

Sur paper_accounts, des colonnes facultatives : la fin du blocage de la semaine, et le capital
du debut de la semaine si le trader en a change depuis. Le retour arriere les supprime : ni
l'un ni l'autre n'est plus retenu.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "paper_accounts"
CHECKS = {
    "ck_paper_accounts_week_capital": "week_capital > 0",
    "ck_paper_accounts_week_complete": "(week_capital IS NULL) = (week_capital_until IS NULL)",
}


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("weekly_loss_blocked_until", sa.DateTime(timezone=True)))
    op.add_column(TABLE, sa.Column("week_capital", sa.Numeric(20, 8)))
    op.add_column(TABLE, sa.Column("week_capital_until", sa.DateTime(timezone=True)))
    for name, condition in CHECKS.items():
        op.create_check_constraint(name, TABLE, condition)


def downgrade() -> None:
    for name in CHECKS:
        op.drop_constraint(name, TABLE, type_="check")
    for column in ("week_capital_until", "week_capital", "weekly_loss_blocked_until"):
        op.drop_column(TABLE, column)

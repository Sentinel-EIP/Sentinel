"""Le gilet sur MT5 : capital du debut du jour et de la semaine, blocages retenus
(docs/API.md, 8.4).

Colonnes facultatives, remplies au message suivant de l'Expert Advisor. Le retour arriere les
supprime : un blocage en cours sur MT5 serait perdu.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "mt5_accounts"
DATES = ("day_start", "week_start", "loss_blocked_until", "weekly_loss_blocked_until")
AMOUNTS = ("day_capital", "week_capital", "funding")


def upgrade() -> None:
    for name in DATES:
        op.add_column(TABLE, sa.Column(name, sa.DateTime(timezone=True)))
    for name in AMOUNTS:
        op.add_column(TABLE, sa.Column(name, sa.Numeric(20, 8)))


def downgrade() -> None:
    for name in (*DATES, *AMOUNTS):
        op.drop_column(TABLE, name)

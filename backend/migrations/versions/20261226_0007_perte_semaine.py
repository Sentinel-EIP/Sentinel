"""Gilet pare-balles : blocage par la perte de la semaine memorise (docs/API.md, 5.2).

Une colonne facultative sur paper_accounts. Le retour arriere la supprime : un blocage de
la semaine n'est plus retenu.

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

TABLE, COLUMN = "paper_accounts", "weekly_loss_blocked_until"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column(COLUMN, sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column(TABLE, COLUMN)

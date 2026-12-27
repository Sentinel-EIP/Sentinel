"""Positions : identifiant choisi par le front, pour qu'une demande envoyee deux fois
n'ouvre qu'une position (docs/API.md, 5.4).

Une colonne facultative et son unicite par trader. Le retour arriere les supprime : une
demande renvoyee ouvrirait alors une seconde position, comme avant.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "positions"
UNIQUE = "uq_positions_user_client_order"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("client_order_id", sa.Uuid()))
    op.create_unique_constraint(UNIQUE, TABLE, ["user_id", "client_order_id"])


def downgrade() -> None:
    op.drop_constraint(UNIQUE, TABLE)
    op.drop_column(TABLE, "client_order_id")

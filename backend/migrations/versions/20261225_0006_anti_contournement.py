"""Gilet pare-balles : hausse de capital en attente et blocage du jour memorise
(docs/API.md, 5.1 et 5.2).

Trois colonnes facultatives sur paper_accounts. Le retour arriere les supprime :
une hausse en attente est oubliee (le capital en vigueur reste), et un blocage du jour
n'est plus retenu.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "paper_accounts"
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("pending_capital", sa.Numeric(20, 8)))
    op.add_column(TABLE, sa.Column("pending_effective_at", TS))
    op.add_column(TABLE, sa.Column("loss_blocked_until", TS))
    op.create_check_constraint("ck_paper_accounts_pending_capital", TABLE, "pending_capital > 0")
    op.create_check_constraint(
        "ck_paper_accounts_pending_complete",
        TABLE,
        "(pending_capital IS NULL) = (pending_effective_at IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_paper_accounts_pending_complete", TABLE)
    op.drop_constraint("ck_paper_accounts_pending_capital", TABLE)
    op.drop_column(TABLE, "loss_blocked_until")
    op.drop_column(TABLE, "pending_effective_at")
    op.drop_column(TABLE, "pending_capital")

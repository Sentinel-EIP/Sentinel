"""Pont MT5 : le compte du courtier, ses positions, leurs fermetures et leurs stops deplaces
(docs/PONT-MT5.md, partie 4).

Quatre tables a part de la simulation, et le compte vu par chaque pont. Le retour arriere les
supprime : l'Expert Advisor renverrait la semaine en cours, l'historique d'avant serait perdu.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-28
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _ts(name: str, nullable: bool = False) -> sa.Column[Any]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _amount(name: str, nullable: bool = False) -> sa.Column[Any]:
    return sa.Column(name, sa.Numeric(20, 8), nullable=nullable)


def _account(**options: Any) -> sa.Column[Any]:
    reference = sa.ForeignKey("mt5_accounts.id", ondelete="CASCADE")
    return sa.Column("account_id", sa.Integer(), reference, nullable=False, **options)


def _create_positions() -> None:
    op.create_table(
        "mt5_positions",
        sa.Column("id", sa.Integer(), primary_key=True),
        _account(),
        sa.Column("position_id", sa.BigInteger(), nullable=False),
        sa.Column("broker_symbol", sa.String(64), nullable=False),
        sa.Column("side", sa.String(5), nullable=False),
        _amount("quantity"),
        _amount("total_quantity"),
        _amount("closed_quantity"),
        _amount("entry_price"),
        _amount("stop_price", nullable=True),
        _amount("target_price", nullable=True),
        sa.Column("from_sentinel", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(6), nullable=False),
        _ts("opened_at"),
        _ts("closed_at", nullable=True),
        _amount("exit_price", nullable=True),
        sa.Column("close_reason", sa.String(11)),
        _amount("pnl", nullable=True),
        sa.UniqueConstraint("account_id", "position_id", name="uq_mt5_positions_account_position"),
        sa.CheckConstraint("side IN ('long', 'short')", name="ck_mt5_positions_side"),
        sa.CheckConstraint("status IN ('open', 'closed')", name="ck_mt5_positions_status"),
        sa.CheckConstraint(
            "quantity > 0 AND entry_price > 0 AND stop_price > 0 AND target_price > 0 "
            "AND exit_price > 0 AND total_quantity > 0 AND closed_quantity >= 0",
            name="ck_mt5_positions_positive",
        ),
        sa.CheckConstraint(
            "(status = 'closed') = (closed_at IS NOT NULL) "
            "AND (status = 'closed') = (exit_price IS NOT NULL) "
            "AND (status = 'closed') = (close_reason IS NOT NULL) "
            "AND (status = 'closed') = (pnl IS NOT NULL)",
            name="ck_mt5_positions_closed_complete",
        ),
    )
    op.create_index(
        "ix_mt5_positions_account_status_opened",
        "mt5_positions",
        ["account_id", "status", "opened_at"],
    )


def _create_closures() -> None:
    op.create_table(
        "mt5_closures",
        _account(primary_key=True),
        sa.Column("close_id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("position_id", sa.BigInteger(), nullable=False),
        _amount("quantity"),
        _amount("exit_price"),
        _amount("pnl"),
        sa.Column("close_reason", sa.String(11), nullable=False),
        _ts("closed_at"),
        sa.CheckConstraint("quantity > 0 AND exit_price > 0", name="ck_mt5_closures_positive"),
        sa.CheckConstraint(
            "close_reason IN ('stop_loss', 'take_profit', 'manual', 'stop_out')",
            name="ck_mt5_closures_close_reason",
        ),
    )
    op.create_index("ix_mt5_closures_account_closed", "mt5_closures", ["account_id", "closed_at"])
    op.create_index(
        "ix_mt5_closures_account_position", "mt5_closures", ["account_id", "position_id"]
    )


def _create_changes() -> None:
    op.create_table(
        "mt5_position_changes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "mt5_position_id",
            sa.Integer(),
            sa.ForeignKey("mt5_positions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        _amount("old_stop_price", nullable=True),
        _amount("new_stop_price", nullable=True),
        _amount("old_target_price", nullable=True),
        _amount("new_target_price", nullable=True),
        _ts("modified_at"),
    )
    op.create_index(
        "ix_mt5_position_changes_mt5_position_id", "mt5_position_changes", ["mt5_position_id"]
    )


def upgrade() -> None:
    op.create_table(
        "mt5_accounts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("account_ref", sa.String(64), nullable=False),
        sa.Column("currency", sa.String(8), nullable=False),
        _ts("history_since"),
        _ts("created_at"),
        sa.UniqueConstraint("user_id", "account_ref", name="uq_mt5_accounts_user_ref"),
    )
    _create_positions()
    _create_closures()
    _create_changes()
    op.add_column("mt5_bridges", sa.Column("account_id", sa.Integer()))
    op.create_foreign_key(
        "mt5_bridges_account_id_fkey",
        "mt5_bridges",
        "mt5_accounts",
        ["account_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_mt5_bridges_account_id", "mt5_bridges", ["account_id"])


def downgrade() -> None:
    op.drop_column("mt5_bridges", "account_id")
    for table in ("mt5_position_changes", "mt5_closures", "mt5_positions", "mt5_accounts"):
        op.drop_table(table)

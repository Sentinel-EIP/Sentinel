"""Gilet pare-balles de la beta : compte simule, regles du trader, positions
simulees, modifications de stop et journal des controles (#174, #211 ;
docs/API.md, partie 5).

Cinq tables neuves, rattachees a l'utilisateur (ON DELETE CASCADE). Le
retour arriere les supprime : rien d'autre ne change.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = sa.DateTime(timezone=True)
AMOUNT = sa.Numeric(20, 8)  # prix, quantites, montants : decimal exact


def _user_fk(primary_key: bool = False) -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(
        "user_id",
        sa.Integer,
        sa.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        primary_key=primary_key,
    )


def _order_columns() -> list[sa.Column]:  # type: ignore[type-arg]
    return [
        sa.Column("symbol", sa.String(20), nullable=False),
        sa.Column("side", sa.String(5), nullable=False),
        sa.Column("quantity", AMOUNT, nullable=False),
        sa.Column("entry_price", AMOUNT, nullable=False),
        sa.Column("stop_price", AMOUNT),
        sa.Column("target_price", AMOUNT),
    ]


def upgrade() -> None:
    op.create_table(
        "paper_accounts",
        _user_fk(primary_key=True),
        sa.Column("capital", AMOUNT, nullable=False),
        sa.Column("currency", sa.String(10), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.CheckConstraint("capital > 0", name="ck_paper_accounts_capital"),
    )
    op.create_table(
        "risk_rules",
        _user_fk(primary_key=True),
        sa.Column("kind", sa.String(32), primary_key=True),
        sa.Column("value", sa.Float, nullable=False),
        sa.Column("mode", sa.String(8), nullable=False),
        sa.Column("pending_value", sa.Float),
        sa.Column("pending_mode", sa.String(8)),
        sa.Column("pending_effective_at", TS),
        sa.Column("updated_at", TS, nullable=False),
        sa.CheckConstraint(
            "kind IN ('max_risk_per_trade_pct', 'max_daily_trades', 'max_daily_loss_pct', "
            "'max_weekly_loss_pct', 'max_total_exposure_pct', 'require_stop')",
            name="ck_risk_rules_kind",
        ),
        sa.CheckConstraint("mode IN ('warn', 'block')", name="ck_risk_rules_mode"),
        sa.CheckConstraint(
            "pending_mode IS NULL OR pending_mode IN ('warn', 'block')",
            name="ck_risk_rules_pending_mode",
        ),
        sa.CheckConstraint(
            "(pending_value IS NULL) = (pending_mode IS NULL) "
            "AND (pending_value IS NULL) = (pending_effective_at IS NULL)",
            name="ck_risk_rules_pending_complete",
        ),
    )
    op.create_table(
        "positions",
        sa.Column("id", sa.Integer, primary_key=True),
        _user_fk(),
        *_order_columns(),
        sa.Column("mode", sa.String(10), nullable=False),
        sa.Column("status", sa.String(6), nullable=False),
        sa.Column("opened_at", TS, nullable=False),
        sa.Column("closed_at", TS),
        sa.Column("exit_price", AMOUNT),
        sa.Column("close_reason", sa.String(11)),
        sa.CheckConstraint("side IN ('long', 'short')", name="ck_positions_side"),
        sa.CheckConstraint("status IN ('open', 'closed')", name="ck_positions_status"),
        sa.CheckConstraint("mode IN ('simulation', 'real')", name="ck_positions_mode"),
        sa.CheckConstraint(
            "quantity > 0 AND entry_price > 0 AND stop_price > 0 "
            "AND target_price > 0 AND exit_price > 0",
            name="ck_positions_positive",
        ),
        sa.CheckConstraint(
            "close_reason IN ('stop_loss', 'take_profit', 'manual', 'stop_out')",
            name="ck_positions_close_reason",
        ),
        sa.CheckConstraint(
            "(status = 'closed') = (closed_at IS NOT NULL) "
            "AND (status = 'closed') = (exit_price IS NOT NULL) "
            "AND (status = 'closed') = (close_reason IS NOT NULL)",
            name="ck_positions_closed_complete",
        ),
        sa.CheckConstraint("closed_at >= opened_at", name="ck_positions_closed_after_opened"),
    )
    op.create_index(
        "ix_positions_user_status_opened", "positions", ["user_id", "status", "opened_at"]
    )
    op.create_table(
        "position_changes",
        sa.Column("id", sa.Integer, primary_key=True),
        _user_fk(),
        sa.Column(
            "position_id",
            sa.Integer,
            sa.ForeignKey("positions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("old_stop_price", AMOUNT),
        sa.Column("new_stop_price", AMOUNT),
        sa.Column("old_target_price", AMOUNT),
        sa.Column("new_target_price", AMOUNT),
        sa.Column("modified_at", TS, nullable=False),
        sa.CheckConstraint(
            "old_stop_price > 0 AND new_stop_price > 0 "
            "AND old_target_price > 0 AND new_target_price > 0",
            name="ck_position_changes_positive",
        ),
        sa.CheckConstraint(
            "COALESCE(old_stop_price, 0) <> COALESCE(new_stop_price, 0) "
            "OR COALESCE(old_target_price, 0) <> COALESCE(new_target_price, 0)",
            name="ck_position_changes_changed",
        ),
    )
    op.create_index(
        "ix_position_changes_position_modified", "position_changes", ["position_id", "modified_at"]
    )
    op.create_index(
        "ix_position_changes_user_modified", "position_changes", ["user_id", "modified_at"]
    )
    op.create_table(
        "risk_checks",
        sa.Column("id", sa.Integer, primary_key=True),
        _user_fk(),
        sa.Column("position_id", sa.Integer, sa.ForeignKey("positions.id", ondelete="SET NULL")),
        *_order_columns(),
        sa.Column("decision", sa.String(5), nullable=False),
        sa.Column("amount_at_risk", AMOUNT, nullable=False),
        sa.Column("risk_pct", sa.Float, nullable=False),
        sa.Column("violations", sa.JSON, nullable=False),
        sa.Column("acknowledged_warnings", sa.Boolean, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.CheckConstraint("decision IN ('ok', 'warn', 'block')", name="ck_risk_checks_decision"),
    )
    op.create_index("ix_risk_checks_user_created", "risk_checks", ["user_id", "created_at"])
    op.create_index("ix_risk_checks_position", "risk_checks", ["position_id"])


def downgrade() -> None:
    op.drop_table("risk_checks")
    op.drop_table("position_changes")
    op.drop_table("positions")
    op.drop_table("risk_rules")
    op.drop_table("paper_accounts")

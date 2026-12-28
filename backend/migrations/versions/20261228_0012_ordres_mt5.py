"""Ordres envoyes au courtier depuis Sentinel (docs/PONT-MT5.md, partie 5 ; docs/API.md, 8.6).

Une table a part. Le retour arriere la supprime : les positions restent, mais on ne sait plus
lesquelles viennent d'un ordre confirme dans Sentinel (audit_logs le garde).

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-28
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _ts(name: str, nullable: bool = False) -> sa.Column[Any]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _amount(name: str, nullable: bool = False) -> sa.Column[Any]:
    return sa.Column(name, sa.Numeric(20, 8), nullable=nullable)


def _reference(name: str, target: str) -> sa.Column[Any]:
    return sa.Column(name, sa.Integer(), sa.ForeignKey(target, ondelete="CASCADE"), nullable=False)


def _request_columns() -> list[sa.Column[Any]]:
    return [
        _reference("user_id", "users.id"),
        _reference("account_id", "mt5_accounts.id"),
        _reference("bridge_id", "mt5_bridges.id"),
        sa.Column("client_order_id", sa.Uuid(), nullable=False),
        sa.Column("bridge_order_id", sa.String(20), nullable=False, unique=True),
        sa.Column("symbol", sa.String(20), nullable=False),
        sa.Column("broker_symbol", sa.String(64), nullable=False),
        sa.Column("side", sa.String(5), nullable=False),
        _amount("quantity"),
        _amount("stop_price", nullable=True),
        _amount("target_price", nullable=True),
        _amount("entry_price"),
        sa.Column("risk_check", sa.JSON(), nullable=False),
        sa.Column("acknowledged_warnings", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(8), nullable=False),
        _ts("created_at"),
        _ts("expires_at"),
        _ts("sent_at", nullable=True),
    ]


def _result_columns() -> list[sa.Column[Any]]:
    return [
        _ts("answered_at", nullable=True),
        sa.Column("broker_order_id", sa.BigInteger()),
        sa.Column("position_id", sa.BigInteger()),
        _amount("filled_quantity", nullable=True),
        _amount("filled_price", nullable=True),
        _ts("filled_at", nullable=True),
        sa.Column("rejected_by", sa.String(8)),
        sa.Column("reason", sa.String(32)),
        sa.Column("message", sa.String(200)),
        sa.Column("retcode", sa.Integer()),
    ]


def upgrade() -> None:
    op.create_table(
        "mt5_orders",
        sa.Column("id", sa.Integer(), primary_key=True),
        *_request_columns(),
        *_result_columns(),
        sa.UniqueConstraint("user_id", "client_order_id", name="uq_mt5_orders_user_client_order"),
        sa.CheckConstraint("side IN ('long', 'short')", name="ck_mt5_orders_side"),
        sa.CheckConstraint(
            "status IN ('waiting', 'sent', 'filled', 'rejected')", name="ck_mt5_orders_status"
        ),
        sa.CheckConstraint(
            "quantity > 0 AND entry_price > 0 AND stop_price > 0 AND target_price > 0 "
            "AND filled_quantity > 0 AND filled_price > 0",
            name="ck_mt5_orders_positive",
        ),
        sa.CheckConstraint(
            "(status = 'filled') = (filled_quantity IS NOT NULL) "
            "AND (status = 'filled') = (filled_price IS NOT NULL) "
            "AND (status = 'filled') = (position_id IS NOT NULL) "
            "AND (status = 'rejected') = (rejected_by IS NOT NULL) "
            "AND (status = 'rejected') = (reason IS NOT NULL)",
            name="ck_mt5_orders_result_complete",
        ),
    )
    op.create_index(
        "ix_mt5_orders_waiting",
        "mt5_orders",
        ["bridge_id"],
        postgresql_where=sa.text("status = 'waiting'"),
    )


def downgrade() -> None:
    op.drop_table("mt5_orders")

"""Actifs suivis (BTCEUR, ETHEUR, SOLEUR), source et date de collecte des bougies.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-30
"""

from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = sa.DateTime(timezone=True)

# Jalon 1 : trois paires minimum.
ASSETS = [
    ("BTCEUR", "BTC", "EUR", "Bitcoin"),
    ("ETHEUR", "ETH", "EUR", "Ethereum"),
    ("SOLEUR", "SOL", "EUR", "Solana"),
]


def upgrade() -> None:
    assets = op.create_table(
        "assets",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("symbol", sa.String(20), nullable=False),
        sa.Column("base", sa.String(10), nullable=False),
        sa.Column("quote", sa.String(10), nullable=False),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("type", sa.String(16), nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False),
        sa.Column("created_at", TS, nullable=False),
    )
    op.create_index("ix_assets_symbol", "assets", ["symbol"], unique=True)
    now = datetime.now(UTC)
    op.bulk_insert(
        assets,
        [
            {
                "symbol": symbol,
                "base": base,
                "quote": quote,
                "name": name,
                "type": "crypto",
                "source": "binance",
                "is_active": True,
                "created_at": now,
            }
            for symbol, base, quote, name in ASSETS
        ],
    )

    # Hypertable compressee : TimescaleDB accepte l'ajout d'une colonne avec un
    # defaut constant (source) ou nullable (collected_at), pas un defaut calcule.
    # Les bougies deja en base viennent toutes de Binance ; leur date de collecte
    # est inconnue et reste vide.
    op.add_column(
        "candles",
        sa.Column("source", sa.String(16), nullable=False, server_default="binance"),
    )
    op.add_column("candles", sa.Column("collected_at", TS, nullable=True))


def downgrade() -> None:
    op.drop_column("candles", "collected_at")
    op.drop_column("candles", "source")
    op.drop_index("ix_assets_symbol", table_name="assets")
    op.drop_table("assets")

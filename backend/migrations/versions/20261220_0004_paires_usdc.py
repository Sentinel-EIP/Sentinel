"""Paires USDC pour la beta : BTCUSDC, ETHUSDC, SOLUSDC remplacent les paires EUR.

Decision du 20/12 (docs/API.md, partie 7) : volume environ 55 fois celui de
l'euro, historique depuis 2018, devise du produit (affichee « $ »), et l'USDT
n'est plus tradable au comptant par un testeur europeen (MiCA).

Les paires EUR sont desactivees, pas supprimees : leurs bougies restent en
base, mais ne sont plus collectees ni listees (un actif desactive disparait des
routes). La collecte charge l'historique des paires USDC au premier passage
(MARKET_BACKFILL_DAYS).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-20
"""

from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EUR_PAIRS = ("BTCEUR", "ETHEUR", "SOLEUR")
USDC_PAIRS = [
    ("BTCUSDC", "BTC", "Bitcoin"),
    ("ETHUSDC", "ETH", "Ethereum"),
    ("SOLUSDC", "SOL", "Solana"),
]


def upgrade() -> None:
    op.execute(
        sa.text("UPDATE assets SET is_active = false WHERE symbol IN :symbols").bindparams(
            sa.bindparam("symbols", EUR_PAIRS, expanding=True)
        )
    )
    # ON CONFLICT : une paire deja ajoutee a la main est seulement reactivee.
    insert = sa.text(
        "INSERT INTO assets (symbol, base, quote, name, type, source, is_active, created_at) "
        "VALUES (:symbol, :base, 'USDC', :name, 'crypto', 'binance', true, :now) "
        "ON CONFLICT (symbol) DO UPDATE SET is_active = true"
    )
    now = datetime.now(UTC)
    for symbol, base, name in USDC_PAIRS:
        op.execute(insert.bindparams(symbol=symbol, base=base, name=name, now=now))


def downgrade() -> None:
    # Les bougies USDC deja collectees restent en base, comme celles d'un actif desactive.
    op.execute(
        sa.text("DELETE FROM assets WHERE symbol IN :symbols").bindparams(
            sa.bindparam("symbols", [s for s, _, _ in USDC_PAIRS], expanding=True)
        )
    )
    op.execute(
        sa.text("UPDATE assets SET is_active = true WHERE symbol IN :symbols").bindparams(
            sa.bindparam("symbols", EUR_PAIRS, expanding=True)
        )
    )

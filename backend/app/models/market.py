"""Donnees de marche : actifs suivis et bougies OHLCV.

En production, `candles` est une hypertable TimescaleDB (migration), compressee
apres 30 jours. La cle (symbol, timeframe, ts) rend l'ingestion idempotente.
"""

from datetime import datetime

from sqlalchemy import Column, DateTime
from sqlmodel import Field, SQLModel

from app.models.base import utcnow


class Asset(SQLModel, table=True):
    """Actif suivi. Un actif actif (`is_active`) est collecte a chaque passage."""

    __tablename__ = "assets"

    id: int | None = Field(default=None, primary_key=True)
    symbol: str = Field(max_length=20, unique=True, index=True)  # ex. BTCUSDC
    base: str = Field(max_length=10)  # ex. BTC
    quote: str = Field(max_length=10)  # ex. USDC
    name: str = Field(max_length=64)  # ex. Bitcoin
    type: str = Field(default="crypto", max_length=16)
    source: str = Field(default="binance", max_length=16)
    is_active: bool = Field(default=True)
    created_at: datetime = Field(
        default_factory=utcnow, sa_column=Column(DateTime(timezone=True), nullable=False)
    )


class Candle(SQLModel, table=True):
    __tablename__ = "candles"

    symbol: str = Field(max_length=20, primary_key=True)
    timeframe: str = Field(max_length=8, primary_key=True)  # ex. 1h, 1d
    # Ouverture de la bougie, UTC. Dernier element de la cle : colonne de
    # partitionnement de l'hypertable.
    ts: datetime = Field(sa_column=Column(DateTime(timezone=True), primary_key=True))
    open: float
    high: float
    low: float
    close: float
    volume: float
    # D'ou vient la bougie, et quand elle a ete recuperee (UTC). collected_at est
    # vide pour les bougies collectees avant l'ajout de la colonne.
    source: str = Field(default="binance", max_length=16)
    collected_at: datetime | None = Field(
        default_factory=utcnow, sa_column=Column(DateTime(timezone=True), nullable=True)
    )

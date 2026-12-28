"""Pont MT5 (docs/PONT-MT5.md). Tables a part de celles de la simulation : une position MT5
ne se melange jamais au compte simule. Tout appartient a un trader (ON DELETE CASCADE)."""

from datetime import datetime

from sqlalchemy import Column, DateTime, Index, text
from sqlmodel import Field, SQLModel

from app.models.base import utcnow


def _ts(nullable: bool = False) -> Column:  # type: ignore[type-arg]
    return Column(DateTime(timezone=True), nullable=nullable)


class Mt5Bridge(SQLModel, table=True):
    """Un MetaTrader relie a un compte Sentinel. Le jeton n'est stocke que sous forme
    d'empreinte ; une ligne revoquee est gardee, pour savoir qui a ete relie et quand."""

    __tablename__ = "mt5_bridges"
    __table_args__ = (
        # Un seul pont actif par trader, meme si deux appairages arrivent ensemble.
        Index(
            "uq_mt5_bridges_active_user",
            "user_id",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
            sqlite_where=text("revoked_at IS NULL"),
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", ondelete="CASCADE")
    token_hash: str = Field(max_length=64, unique=True)
    paired_at: datetime = Field(default_factory=utcnow, sa_column=_ts())
    revoked_at: datetime | None = Field(default=None, sa_column=_ts(nullable=True))

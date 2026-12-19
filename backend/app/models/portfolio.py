"""Gilet pare-balles de la beta : compte simule, regles du trader, positions et
journal des controles (contrat front-back, docs/API.md, partie 5).

Tout appartient a un utilisateur (#211) : supprimer le compte supprime ces
lignes (ON DELETE CASCADE). Les montants sont dans la devise de cotation des
paires suivies (`currency`). Paper trading seulement : `mode` = simulation.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, CheckConstraint, Column, DateTime, Index
from sqlmodel import Field, SQLModel

from app.models.base import utcnow


def _ts(nullable: bool = False) -> Column:  # type: ignore[type-arg]
    return Column(DateTime(timezone=True), nullable=nullable)


class PaperAccount(SQLModel, table=True):
    """Le capital declare par le trader : la base de calcul de ses limites."""

    __tablename__ = "paper_accounts"
    __table_args__ = (CheckConstraint("capital > 0", name="ck_paper_accounts_capital"),)

    user_id: int = Field(foreign_key="users.id", ondelete="CASCADE", primary_key=True)
    capital: float
    currency: str = Field(default="USDC", max_length=10)
    created_at: datetime = Field(default_factory=utcnow, sa_column=_ts())
    updated_at: datetime = Field(default_factory=utcnow, sa_column=_ts())


class RiskRule(SQLModel, table=True):
    """Une limite reglee par le trader. Sans ligne, la valeur par defaut s'applique
    (app.risk.limits.DEFAULT_RULES). Un assouplissement attend dans pending_*."""

    __tablename__ = "risk_rules"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('max_risk_per_trade_pct', 'max_daily_trades', 'max_daily_loss_pct')",
            name="ck_risk_rules_kind",
        ),
        CheckConstraint("mode IN ('warn', 'block')", name="ck_risk_rules_mode"),
        CheckConstraint(
            "pending_mode IS NULL OR pending_mode IN ('warn', 'block')",
            name="ck_risk_rules_pending_mode",
        ),
        # Un changement en attente a toujours sa valeur, son mode et son heure.
        CheckConstraint(
            "(pending_value IS NULL) = (pending_mode IS NULL) "
            "AND (pending_value IS NULL) = (pending_effective_at IS NULL)",
            name="ck_risk_rules_pending_complete",
        ),
    )

    user_id: int = Field(foreign_key="users.id", ondelete="CASCADE", primary_key=True)
    kind: str = Field(max_length=32, primary_key=True)  # app.risk.limits.LimitKind
    value: float
    mode: str = Field(max_length=8)
    pending_value: float | None = None
    pending_mode: str | None = Field(default=None, max_length=8)
    pending_effective_at: datetime | None = Field(default=None, sa_column=_ts(nullable=True))
    updated_at: datetime = Field(default_factory=utcnow, sa_column=_ts())


class Position(SQLModel, table=True):
    """Une position simulee, ouverte au prix du flux en direct."""

    __tablename__ = "positions"
    __table_args__ = (
        CheckConstraint("side IN ('long', 'short')", name="ck_positions_side"),
        CheckConstraint("status IN ('open', 'closed')", name="ck_positions_status"),
        CheckConstraint("mode IN ('simulation', 'real')", name="ck_positions_mode"),
        CheckConstraint("quantity > 0 AND entry_price > 0", name="ck_positions_positive"),
        CheckConstraint(
            "(status = 'closed') = (closed_at IS NOT NULL) "
            "AND (status = 'closed') = (exit_price IS NOT NULL)",
            name="ck_positions_closed_complete",
        ),
        Index("ix_positions_user_status_opened", "user_id", "status", "opened_at"),
    )

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", ondelete="CASCADE")
    symbol: str = Field(max_length=20)
    side: str = Field(max_length=5)
    quantity: float
    entry_price: float
    stop_price: float | None = None
    target_price: float | None = None
    mode: str = Field(default="simulation", max_length=10)
    status: str = Field(default="open", max_length=6)
    opened_at: datetime = Field(default_factory=utcnow, sa_column=_ts())
    closed_at: datetime | None = Field(default=None, sa_column=_ts(nullable=True))
    exit_price: float | None = None


class RiskCheck(SQLModel, table=True):
    """Journal : chaque controle fait a l'ouverture d'une position, refusee ou non.

    position_id est vide quand la position n'a pas ete ouverte (bloquee, ou
    avertissement non confirme)."""

    __tablename__ = "risk_checks"
    __table_args__ = (
        CheckConstraint("decision IN ('ok', 'warn', 'block')", name="ck_risk_checks_decision"),
        Index("ix_risk_checks_user_created", "user_id", "created_at"),
    )

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", ondelete="CASCADE")
    position_id: int | None = Field(default=None, foreign_key="positions.id", ondelete="SET NULL")
    symbol: str = Field(max_length=20)
    side: str = Field(max_length=5)
    quantity: float
    entry_price: float
    stop_price: float | None = None
    target_price: float | None = None
    decision: str = Field(max_length=5)
    amount_at_risk: float
    risk_pct: float
    # Les limites depassees, au format du contrat (kind, mode, limit, value, message).
    violations: list[dict[str, Any]] = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False)
    )
    acknowledged_warnings: bool = Field(default=False)
    created_at: datetime = Field(default_factory=utcnow, sa_column=_ts())

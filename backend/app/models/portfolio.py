"""Gilet pare-balles de la beta : compte simule, regles du trader, positions,
modifications de stop et journal des controles (contrat front-back, docs/API.md,
partie 5). Noms et valeurs communs avec le contrat v0.2 de Sentinel-Lab (#138).

Tout appartient a un utilisateur (#211) : supprimer le compte supprime ces
lignes (ON DELETE CASCADE). Les montants sont dans la devise de cotation des
paires suivies (`currency`), les quantites en unites de l'actif de base (0.05 =
0,05 BTC), jamais en lots. Paper trading seulement : `mode` = simulation.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import JSON, CheckConstraint, Column, DateTime, Index, Numeric, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.models.base import utcnow


def _ts(nullable: bool = False) -> Column:  # type: ignore[type-arg]
    return Column(DateTime(timezone=True), nullable=nullable)


def _updated_at() -> Column:  # type: ignore[type-arg]
    return Column(DateTime(timezone=True), nullable=False, onupdate=utcnow)


def _amount(nullable: bool = False) -> Column:  # type: ignore[type-arg]
    """Prix, quantite ou montant : decimal exact en base (8 decimales, comme les
    quantites de Binance), nombre a virgule dans le code (le moteur du gilet)."""
    return Column(Numeric(20, 8, asdecimal=False), nullable=nullable)


class PaperAccount(SQLModel, table=True):
    """Le capital declare par le trader : la base de calcul de ses limites."""

    __tablename__ = "paper_accounts"
    __table_args__ = (
        CheckConstraint("capital > 0", name="ck_paper_accounts_capital"),
        CheckConstraint("pending_capital > 0", name="ck_paper_accounts_pending_capital"),
        CheckConstraint(
            "(pending_capital IS NULL) = (pending_effective_at IS NULL)",
            name="ck_paper_accounts_pending_complete",
        ),
        CheckConstraint("week_capital > 0", name="ck_paper_accounts_week_capital"),
        CheckConstraint(
            "(week_capital IS NULL) = (week_capital_until IS NULL)",
            name="ck_paper_accounts_week_complete",
        ),
    )

    user_id: int = Field(foreign_key="users.id", ondelete="CASCADE", primary_key=True)
    capital: float = Field(sa_column=_amount())
    currency: str = Field(default="USDC", max_length=10)
    # Hausse de capital demandee : elle attend minuit.
    pending_capital: float | None = Field(default=None, sa_column=_amount(nullable=True))
    pending_effective_at: datetime | None = Field(default=None, sa_column=_ts(nullable=True))
    # Capital du debut de la semaine, retenu quand le trader en change : une hausse ne compte
    # pour la limite de la semaine qu'a partir du lundi suivant.
    week_capital: float | None = Field(default=None, sa_column=_amount(nullable=True))
    week_capital_until: datetime | None = Field(default=None, sa_column=_ts(nullable=True))
    # Blocage par la perte du jour, puis de la semaine, deja constate : il tient jusqu'a
    # cette heure, meme si la perte latente diminue.
    loss_blocked_until: datetime | None = Field(default=None, sa_column=_ts(nullable=True))
    weekly_loss_blocked_until: datetime | None = Field(default=None, sa_column=_ts(nullable=True))
    created_at: datetime = Field(default_factory=utcnow, sa_column=_ts())
    updated_at: datetime = Field(default_factory=utcnow, sa_column=_updated_at())


class RiskRule(SQLModel, table=True):
    """Une limite reglee par le trader. Sans ligne, la valeur par defaut s'applique
    (app.risk.limits.DEFAULT_RULES). Un assouplissement attend dans pending_*.

    Le trading de revanche n'est pas une limite reglee par le trader : ses seuils sont
    des parametres de l'analyse du comportement."""

    __tablename__ = "risk_rules"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('max_risk_per_trade_pct', 'max_daily_trades', 'max_daily_loss_pct', "
            "'max_weekly_loss_pct', 'max_total_exposure_pct', 'require_stop')",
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
    updated_at: datetime = Field(default_factory=utcnow, sa_column=_updated_at())


class Position(SQLModel, table=True):
    """Une position simulee, ouverte au prix du flux en direct."""

    __tablename__ = "positions"
    __table_args__ = (
        CheckConstraint("side IN ('long', 'short')", name="ck_positions_side"),
        CheckConstraint("status IN ('open', 'closed')", name="ck_positions_status"),
        CheckConstraint("mode IN ('simulation', 'real')", name="ck_positions_mode"),
        # Un prix absent (NULL) passe : le controle ne porte que sur les prix donnes.
        CheckConstraint(
            "quantity > 0 AND entry_price > 0 AND stop_price > 0 "
            "AND target_price > 0 AND exit_price > 0",
            name="ck_positions_positive",
        ),
        CheckConstraint(
            "close_reason IN ('stop_loss', 'take_profit', 'manual', 'stop_out')",
            name="ck_positions_close_reason",
        ),
        CheckConstraint(
            "(status = 'closed') = (closed_at IS NOT NULL) "
            "AND (status = 'closed') = (exit_price IS NOT NULL) "
            "AND (status = 'closed') = (close_reason IS NOT NULL)",
            name="ck_positions_closed_complete",
        ),
        CheckConstraint("closed_at >= opened_at", name="ck_positions_closed_after_opened"),
        # Par trader : deux traders peuvent choisir le meme identifiant. Plusieurs NULL passent.
        UniqueConstraint("user_id", "client_order_id", name="uq_positions_user_client_order"),
        Index("ix_positions_user_status_opened", "user_id", "status", "opened_at"),
    )

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", ondelete="CASCADE")
    symbol: str = Field(max_length=20)
    side: str = Field(max_length=5)
    quantity: float = Field(sa_column=_amount())
    entry_price: float = Field(sa_column=_amount())
    stop_price: float | None = Field(default=None, sa_column=_amount(nullable=True))
    target_price: float | None = Field(default=None, sa_column=_amount(nullable=True))
    mode: str = Field(default="simulation", max_length=10)
    status: str = Field(default="open", max_length=6)
    opened_at: datetime = Field(default_factory=utcnow, sa_column=_ts())
    closed_at: datetime | None = Field(default=None, sa_column=_ts(nullable=True))
    exit_price: float | None = Field(default=None, sa_column=_amount(nullable=True))
    # Le gain ou la perte (pnl) n'est pas stocke : il se calcule avec exit_price.
    close_reason: str | None = Field(default=None, max_length=11)
    # Choisi par le front (contrat v0.2) : la meme demande envoyee deux fois n'ouvre qu'une
    # position. NULL si le front n'en a pas donne.
    client_order_id: UUID | None = None


class PositionChange(SQLModel, table=True):
    """Stop ou objectif d'une position ouverte modifie apres coup (PositionModified
    dans le contrat v0.2). Eloigner son stop pour ne pas etre sorti est un
    comportement a risque : l'ancienne valeur doit rester lisible (#197)."""

    __tablename__ = "position_changes"
    __table_args__ = (
        CheckConstraint(
            "old_stop_price > 0 AND new_stop_price > 0 "
            "AND old_target_price > 0 AND new_target_price > 0",
            name="ck_position_changes_positive",
        ),
        # COALESCE : passer de « pas de stop » a un stop est aussi un changement.
        CheckConstraint(
            "COALESCE(old_stop_price, 0) <> COALESCE(new_stop_price, 0) "
            "OR COALESCE(old_target_price, 0) <> COALESCE(new_target_price, 0)",
            name="ck_position_changes_changed",
        ),
        Index("ix_position_changes_position_modified", "position_id", "modified_at"),
        Index("ix_position_changes_user_modified", "user_id", "modified_at"),
    )

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", ondelete="CASCADE")
    position_id: int = Field(foreign_key="positions.id", ondelete="CASCADE")
    old_stop_price: float | None = Field(default=None, sa_column=_amount(nullable=True))
    new_stop_price: float | None = Field(default=None, sa_column=_amount(nullable=True))
    old_target_price: float | None = Field(default=None, sa_column=_amount(nullable=True))
    new_target_price: float | None = Field(default=None, sa_column=_amount(nullable=True))
    modified_at: datetime = Field(default_factory=utcnow, sa_column=_ts())


class RiskCheck(SQLModel, table=True):
    """Journal : chaque controle fait a l'ouverture d'une position, refusee ou non.

    position_id est vide quand la position n'a pas ete ouverte (bloquee, ou
    avertissement non confirme)."""

    __tablename__ = "risk_checks"
    __table_args__ = (
        CheckConstraint("decision IN ('ok', 'warn', 'block')", name="ck_risk_checks_decision"),
        Index("ix_risk_checks_user_created", "user_id", "created_at"),
        Index("ix_risk_checks_position", "position_id"),
    )

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", ondelete="CASCADE")
    position_id: int | None = Field(default=None, foreign_key="positions.id", ondelete="SET NULL")
    symbol: str = Field(max_length=20)
    side: str = Field(max_length=5)
    quantity: float = Field(sa_column=_amount())
    entry_price: float = Field(sa_column=_amount())
    stop_price: float | None = Field(default=None, sa_column=_amount(nullable=True))
    target_price: float | None = Field(default=None, sa_column=_amount(nullable=True))
    decision: str = Field(max_length=5)
    amount_at_risk: float = Field(sa_column=_amount())
    risk_pct: float
    # Les limites depassees, au format du contrat (kind, mode, limit, value, message).
    violations: list[dict[str, Any]] = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False)
    )
    acknowledged_warnings: bool = Field(default=False)
    created_at: datetime = Field(default_factory=utcnow, sa_column=_ts())

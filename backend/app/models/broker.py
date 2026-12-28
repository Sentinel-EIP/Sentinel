"""Pont MT5 (docs/PONT-MT5.md). Tables a part de celles de la simulation : une position MT5
ne se melange jamais au compte simule. Tout appartient a un trader (ON DELETE CASCADE)."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    Index,
    Numeric,
    UniqueConstraint,
    text,
)
from sqlmodel import Field, SQLModel

from app.models.base import utcnow


def _ts(nullable: bool = False) -> Column:  # type: ignore[type-arg]
    return Column(DateTime(timezone=True), nullable=nullable)


def _amount(nullable: bool = False) -> Column:  # type: ignore[type-arg]
    return Column(Numeric(20, 8, asdecimal=False), nullable=nullable)


class Mt5Account(SQLModel, table=True):
    """Un compte chez un courtier, vu par le pont. Garde d'un appairage a l'autre : relier de
    nouveau le meme compte ne remet pas la perte du jour a zero."""

    __tablename__ = "mt5_accounts"
    __table_args__ = (UniqueConstraint("user_id", "account_ref", name="uq_mt5_accounts_user_ref"),)

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", ondelete="CASCADE")
    # Empreinte du numero de compte : le numero lui-meme ne quitte pas la machine du trader.
    account_ref: str = Field(max_length=64)
    currency: str = Field(max_length=8)
    # Les fermetures sont connues depuis cette heure : le lundi du premier contact.
    history_since: datetime = Field(sa_column=_ts())
    # Solde au debut du jour et de la semaine en cours : la base des limites en %.
    day_start: datetime | None = Field(default=None, sa_column=_ts(nullable=True))
    day_capital: float | None = Field(default=None, sa_column=_amount(nullable=True))
    week_start: datetime | None = Field(default=None, sa_column=_ts(nullable=True))
    week_capital: float | None = Field(default=None, sa_column=_amount(nullable=True))
    # Le solde, sans aucun resultat de trade : il ne bouge que par un depot ou un retrait.
    funding: float | None = Field(default=None, sa_column=_amount(nullable=True))
    # Blocage par la perte, deja constate : il tient jusqu'a cette heure (PaperAccount).
    loss_blocked_until: datetime | None = Field(default=None, sa_column=_ts(nullable=True))
    weekly_loss_blocked_until: datetime | None = Field(default=None, sa_column=_ts(nullable=True))
    created_at: datetime = Field(default_factory=utcnow, sa_column=_ts())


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
    # Connu au premier message de l'EA. En changer demande un nouvel appairage.
    account_id: int | None = Field(
        default=None, foreign_key="mt5_accounts.id", ondelete="CASCADE", index=True
    )
    token_hash: str = Field(max_length=64, unique=True)
    paired_at: datetime = Field(default_factory=utcnow, sa_column=_ts())
    revoked_at: datetime | None = Field(default=None, sa_column=_ts(nullable=True))


class Mt5Position(SQLModel, table=True):
    """Une position du compte, prise depuis Sentinel ou directement dans MetaTrader."""

    __tablename__ = "mt5_positions"
    __table_args__ = (
        UniqueConstraint("account_id", "position_id", name="uq_mt5_positions_account_position"),
        CheckConstraint("side IN ('long', 'short')", name="ck_mt5_positions_side"),
        CheckConstraint("status IN ('open', 'closed')", name="ck_mt5_positions_status"),
        CheckConstraint(
            "quantity > 0 AND entry_price > 0 AND stop_price > 0 AND target_price > 0 "
            "AND exit_price > 0 AND total_quantity > 0 AND closed_quantity >= 0",
            name="ck_mt5_positions_positive",
        ),
        CheckConstraint(
            "(status = 'closed') = (closed_at IS NOT NULL) "
            "AND (status = 'closed') = (exit_price IS NOT NULL) "
            "AND (status = 'closed') = (close_reason IS NOT NULL) "
            "AND (status = 'closed') = (pnl IS NOT NULL)",
            name="ck_mt5_positions_closed_complete",
        ),
        Index("ix_mt5_positions_account_status_opened", "account_id", "status", "opened_at"),
    )

    id: int | None = Field(default=None, primary_key=True)
    account_id: int = Field(foreign_key="mt5_accounts.id", ondelete="CASCADE")
    # POSITION_IDENTIFIER de MT5 : ne change jamais, contrairement au ticket.
    position_id: int = Field(sa_type=BigInteger)
    broker_symbol: str = Field(max_length=64)
    side: str = Field(max_length=5)
    # Ouverte : ce qui reste. Fermee : tout ce qui a ete ferme.
    quantity: float = Field(sa_column=_amount())
    # Tout ce qui a ete ouvert, et ce dont la fermeture est connue. S'il reste moins que la
    # difference, une fermeture manque : une perte que Sentinel ne connait pas encore.
    total_quantity: float = Field(sa_column=_amount())
    closed_quantity: float = Field(default=0, sa_column=_amount())
    entry_price: float = Field(sa_column=_amount())
    stop_price: float | None = Field(default=None, sa_column=_amount(nullable=True))
    target_price: float | None = Field(default=None, sa_column=_amount(nullable=True))
    from_sentinel: bool = Field(default=False)
    status: str = Field(default="open", max_length=6)
    opened_at: datetime = Field(sa_column=_ts())
    closed_at: datetime | None = Field(default=None, sa_column=_ts(nullable=True))
    exit_price: float | None = Field(default=None, sa_column=_amount(nullable=True))
    close_reason: str | None = Field(default=None, max_length=11)
    # En devise du compte, frais deduits : donne par le courtier, jamais recalcule.
    pnl: float | None = Field(default=None, sa_column=_amount(nullable=True))


class Mt5Closure(SQLModel, table=True):
    """Une fermeture, complete ou partielle. La perte du jour se compte ici : une position
    fermee aux trois quarts a deja perdu, meme si elle est encore ouverte."""

    __tablename__ = "mt5_closures"
    __table_args__ = (
        CheckConstraint("quantity > 0 AND exit_price > 0", name="ck_mt5_closures_positive"),
        CheckConstraint(
            "close_reason IN ('stop_loss', 'take_profit', 'manual', 'stop_out')",
            name="ck_mt5_closures_close_reason",
        ),
        Index("ix_mt5_closures_account_closed", "account_id", "closed_at"),
        Index("ix_mt5_closures_account_position", "account_id", "position_id"),
    )

    account_id: int = Field(foreign_key="mt5_accounts.id", ondelete="CASCADE", primary_key=True)
    # DEAL_TICKET de MT5 : la meme fermeture envoyee deux fois n'est comptee qu'une fois.
    close_id: int = Field(sa_column=Column(BigInteger, primary_key=True, autoincrement=False))
    position_id: int = Field(sa_type=BigInteger)
    quantity: float = Field(sa_column=_amount())
    exit_price: float = Field(sa_column=_amount())
    pnl: float = Field(sa_column=_amount())
    close_reason: str = Field(max_length=11)
    closed_at: datetime = Field(sa_column=_ts())


class Mt5PositionChange(SQLModel, table=True):
    """Stop ou objectif deplace dans MetaTrader (PositionModified du contrat v0.2)."""

    __tablename__ = "mt5_position_changes"

    id: int | None = Field(default=None, primary_key=True)
    mt5_position_id: int = Field(foreign_key="mt5_positions.id", ondelete="CASCADE", index=True)
    old_stop_price: float | None = Field(default=None, sa_column=_amount(nullable=True))
    new_stop_price: float | None = Field(default=None, sa_column=_amount(nullable=True))
    old_target_price: float | None = Field(default=None, sa_column=_amount(nullable=True))
    new_target_price: float | None = Field(default=None, sa_column=_amount(nullable=True))
    modified_at: datetime = Field(default_factory=utcnow, sa_column=_ts())


class Mt5Order(SQLModel, table=True):
    """Un ordre confirme par le trader. Remis une seule fois a MetaTrader : « expire » et
    « etat inconnu » ne sont pas des statuts, ils se deduisent de l'heure (app.broker.orders)."""

    __tablename__ = "mt5_orders"
    __table_args__ = (
        # Un double clic n'envoie qu'un ordre.
        UniqueConstraint("user_id", "client_order_id", name="uq_mt5_orders_user_client_order"),
        CheckConstraint("side IN ('long', 'short')", name="ck_mt5_orders_side"),
        CheckConstraint(
            "status IN ('waiting', 'sent', 'filled', 'rejected')", name="ck_mt5_orders_status"
        ),
        CheckConstraint(
            "quantity > 0 AND entry_price > 0 AND stop_price > 0 AND target_price > 0 "
            "AND filled_quantity > 0 AND filled_price > 0",
            name="ck_mt5_orders_positive",
        ),
        CheckConstraint(
            "(status = 'filled') = (filled_quantity IS NOT NULL) "
            "AND (status = 'filled') = (filled_price IS NOT NULL) "
            "AND (status = 'filled') = (position_id IS NOT NULL) "
            "AND (status = 'rejected') = (rejected_by IS NOT NULL) "
            "AND (status = 'rejected') = (reason IS NOT NULL)",
            name="ck_mt5_orders_result_complete",
        ),
        # A chaque message de l'EA : reste-t-il un ordre a lui remettre ?
        Index(
            "ix_mt5_orders_waiting",
            "bridge_id",
            postgresql_where=text("status = 'waiting'"),
            sqlite_where=text("status = 'waiting'"),
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", ondelete="CASCADE")
    account_id: int = Field(foreign_key="mt5_accounts.id", ondelete="CASCADE")
    # Le MetaTrader relie au moment du clic : un autre ne recevra jamais cet ordre.
    bridge_id: int = Field(foreign_key="mt5_bridges.id", ondelete="CASCADE")
    client_order_id: UUID  # choisi par le front, contre le double clic
    # Choisi par le serveur et mis par l'EA dans le commentaire MT5, ou un UUID ne tient pas.
    bridge_order_id: str = Field(max_length=20, unique=True)
    symbol: str = Field(max_length=20)
    broker_symbol: str = Field(max_length=64)
    side: str = Field(max_length=5)
    quantity: float = Field(sa_column=_amount())
    stop_price: float | None = Field(default=None, sa_column=_amount(nullable=True))
    target_price: float | None = Field(default=None, sa_column=_amount(nullable=True))
    entry_price: float = Field(sa_column=_amount())  # prix du courtier au moment du controle
    # Le controle du gilet au clic, et si le trader a confirme un avertissement.
    risk_check: dict[str, Any] = Field(sa_column=Column(JSON, nullable=False))
    acknowledged_warnings: bool = Field(default=False)
    status: str = Field(default="waiting", max_length=8)
    created_at: datetime = Field(default_factory=utcnow, sa_column=_ts())
    expires_at: datetime = Field(sa_column=_ts())
    sent_at: datetime | None = Field(default=None, sa_column=_ts(nullable=True))
    # Le resultat : du courtier, ou d'un garde-fou.
    answered_at: datetime | None = Field(default=None, sa_column=_ts(nullable=True))
    broker_order_id: int | None = Field(default=None, sa_type=BigInteger)
    position_id: int | None = Field(default=None, sa_type=BigInteger)
    # Ce que le courtier a vraiment execute : moins que demande si l'EA a arrondi.
    filled_quantity: float | None = Field(default=None, sa_column=_amount(nullable=True))
    filled_price: float | None = Field(default=None, sa_column=_amount(nullable=True))
    filled_at: datetime | None = Field(default=None, sa_column=_ts(nullable=True))
    rejected_by: str | None = Field(default=None, max_length=8)
    reason: str | None = Field(default=None, max_length=32)
    message: str | None = Field(default=None, max_length=200)
    retcode: int | None = Field(default=None)

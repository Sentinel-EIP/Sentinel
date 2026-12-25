"""Compte simule et positions d'un trader : lectures et calculs (docs/API.md, 5.1 et 5.4).

Chaque lecture filtre sur l'utilisateur (#211) : aucune fonction ne lit une ligne
par son seul identifiant.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from fastapi import HTTPException, status
from sqlalchemy import case
from sqlmodel import Session, col, func, select

from app.feed.bus import Price
from app.feed.latest import price_unavailable
from app.models import PaperAccount, Position, User
from app.risk.check import DayState, Order, Side, position_risk
from app.risk.limits import day_start


def lock_user(session: Session, user_id: int) -> None:
    """Une ecriture du gilet a la fois par trader, jusqu'au commit.

    Sans ce verrou, deux ouvertures simultanees verraient toutes les deux « 7 trades
    sur 8 » et passeraient. FOR NO KEY UPDATE (key_share) : ne bloque pas les lignes
    qui referencent ce compte (journal, sessions). SQLite (tests) l'ignore."""
    query = select(User.id).where(User.id == user_id).with_for_update(key_share=True)
    if session.exec(query).one_or_none() is None:
        # Compte supprime par un administrateur depuis le debut de la requete.
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session terminee")


def get_account(session: Session, user_id: int) -> PaperAccount | None:
    return session.get(PaperAccount, user_id)


def open_positions(session: Session, user_id: int) -> Sequence[Position]:
    query = select(Position).where(Position.user_id == user_id, Position.status == "open")
    return session.exec(
        query.order_by(col(Position.opened_at).desc(), col(Position.id).desc())
    ).all()


def list_positions(
    session: Session, user_id: int, status: str | None, limit: int
) -> Sequence[Position]:
    query = select(Position).where(Position.user_id == user_id)
    if status is not None:
        query = query.where(Position.status == status)
    query = query.order_by(col(Position.opened_at).desc(), col(Position.id).desc())
    return session.exec(query.limit(limit)).all()


def find_position(session: Session, user_id: int, position_id: int) -> Position | None:
    """La position, si elle appartient a ce trader ; None sinon, qu'elle existe ou non."""
    query = select(Position).where(Position.id == position_id, Position.user_id == user_id)
    return session.exec(query).one_or_none()


def pnl_at(position: Position, price: float) -> float:
    """Gain (ou perte, negative) de la position a ce prix."""
    # Pas de « -gap » : une vente au prix d'entree afficherait un gain de -0.
    entry = position.entry_price
    gap = price - entry if position.side == Side.LONG else entry - price
    return gap * position.quantity


def pnl_pct(position: Position, pnl: float) -> float:
    """Gain en % de la valeur de la position a l'entree."""
    return pnl / (position.entry_price * position.quantity) * 100


def _price_of(position: Position, prices: Mapping[str, Price]) -> float:
    # Jamais un gain latent compte pour zero faute de prix : la perte du jour
    # serait fausse sans que personne le voie.
    price = prices.get(position.symbol)
    if price is None:
        raise price_unavailable(position.symbol)
    return price.price


def unrealized_pnl(positions: Sequence[Position], prices: Mapping[str, Price]) -> float:
    return sum(pnl_at(p, _price_of(p, prices)) for p in positions)


def at_stake(positions: Sequence[Position], prices: Mapping[str, Price]) -> float:
    """Perte si tous les stops etaient touches, au prix du moment. Sans stop, ou une
    fois le stop depasse, toute la position compte."""
    return sum(
        position_risk(
            Order(Side(p.side), p.quantity, _price_of(p, prices), stop_price=p.stop_price)
        ).amount
        for p in positions
    )


def realized_pnl(session: Session, user_id: int, since: datetime | None = None) -> float:
    """Gain des positions fermees, depuis `since` ou depuis toujours."""
    sign = case((col(Position.side) == Side.LONG.value, 1), else_=-1)
    gain = (col(Position.exit_price) - col(Position.entry_price)) * col(Position.quantity) * sign
    query = select(func.sum(gain)).where(Position.user_id == user_id, Position.status == "closed")
    if since is not None:
        query = query.where(col(Position.closed_at) >= since)
    return float(session.exec(query).one() or 0)


def day_state(session: Session, user_id: int, latent: float, now: datetime) -> DayState:
    """La journee du trader, de minuit a minuit a Paris. Une position prise aujourd'hui
    compte meme fermee : fermer ne « rend » pas son trade."""
    start = day_start(now)
    taken = select(func.count()).where(
        Position.user_id == user_id, col(Position.opened_at) >= start
    )
    return DayState(
        trades=session.exec(taken).one(),
        realized_pnl=realized_pnl(session, user_id, start),
        unrealized_pnl=latent,
    )


@dataclass(frozen=True)
class AccountState:
    account: PaperAccount
    day: DayState
    realized: float
    unrealized: float
    at_stake: float
    open_count: int


def account_state(
    session: Session, account: PaperAccount, prices: Mapping[str, Price], now: datetime
) -> AccountState:
    positions = open_positions(session, account.user_id)
    latent = unrealized_pnl(positions, prices)
    return AccountState(
        account=account,
        day=day_state(session, account.user_id, latent, now),
        realized=realized_pnl(session, account.user_id),
        unrealized=latent,
        at_stake=at_stake(positions, prices),
        open_count=len(positions),
    )

"""Compte simule et positions d'un trader : lectures et calculs (docs/API.md, 5.1 et 5.4).

Chaque lecture filtre sur l'utilisateur (#211) : aucune fonction ne lit une ligne
par son seul identifiant.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import case, or_, update
from sqlmodel import Session, col, func, select

from app.feed.bus import Price
from app.feed.latest import price_unavailable
from app.models import PaperAccount, Position, User
from app.models.base import as_utc
from app.risk.check import DayState, Order, Side, blocked_until, position_risk
from app.risk.limits import LimitKind, Rule, day_start, next_midnight


def lock_user(session: Session, user_id: int) -> None:
    """Une ecriture du gilet a la fois par trader, jusqu'au commit.

    Sans ce verrou, deux ouvertures simultanees verraient toutes les deux « 7 trades
    sur 8 » et passeraient. FOR NO KEY UPDATE (key_share) : ne bloque pas les lignes
    qui referencent ce compte (journal, sessions). SQLite (tests) l'ignore."""
    session.exec(select(User.id).where(User.id == user_id).with_for_update(key_share=True)).one()


def get_account(session: Session, user_id: int) -> PaperAccount | None:
    return session.get(PaperAccount, user_id)


def capital_at(account: PaperAccount, now: datetime) -> float:
    """Le capital en vigueur. Une hausse en attente dont le minuit est passe s'applique
    ici, sans attendre d'ecriture."""
    due = account.pending_effective_at
    if account.pending_capital is not None and due is not None and now >= as_utc(due):
        return account.pending_capital
    return account.capital


def traded_today(session: Session, user_id: int, now: datetime) -> bool:
    """Une position ouverte ou fermee depuis minuit a Paris."""
    start = day_start(now)
    query = select(Position.id).where(
        Position.user_id == user_id,
        or_(col(Position.opened_at) >= start, col(Position.closed_at) >= start),
    )
    return session.exec(query.limit(1)).first() is not None


def change_capital(session: Session, user_id: int, requested: float, now: datetime) -> PaperAccount:
    """Declare ou change le capital. Une hausse assouplit les limites en % : apres un
    trade dans la journee, elle attend minuit, sinon un trader bloque se debloquerait en
    declarant plus. Une baisse, ou une hausse avant tout trade, est immediate.
    La transaction est validee par l'appelant, qui a verrouille le compte (lock_user)."""
    account = get_account(session, user_id)
    if account is None:
        account = PaperAccount(user_id=user_id, capital=requested)
    else:
        account.capital = capital_at(account, now)
        account.pending_capital = account.pending_effective_at = None
        if requested > account.capital and traded_today(session, user_id, now):
            account.pending_capital, account.pending_effective_at = requested, next_midnight(now)
        else:
            account.capital = requested
    session.add(account)
    return account


def remember_loss_block(
    session: Session, user_id: int, rule: Rule, day: DayState, capital: float, now: datetime
) -> bool:
    """Un blocage par la perte du jour, annonce jusqu'a minuit, doit tenir jusqu'a minuit.
    Vrai si le blocage vient d'etre note : l'appelant valide la transaction."""
    until = blocked_until(LimitKind.DAILY_LOSS, rule, day, capital, now)
    if until is None or day.loss_already_blocked:
        return False
    session.exec(
        update(PaperAccount)
        .where(col(PaperAccount.user_id) == user_id)
        .values(loss_blocked_until=until)
    )
    return True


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
    gap = price - position.entry_price
    return (gap if position.side == Side.LONG else -gap) * position.quantity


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


def open_value(positions: Sequence[Position], prices: Mapping[str, Price]) -> float:
    """Valeur des positions ouvertes au prix du moment. Achats et ventes s'ajoutent :
    une vente expose autant qu'un achat."""
    return sum(p.quantity * _price_of(p, prices) for p in positions)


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


def day_state(session: Session, account: PaperAccount, latent: float, now: datetime) -> DayState:
    """La journee du trader, de minuit a minuit a Paris. Une position prise aujourd'hui
    compte meme fermee : fermer ne « rend » pas son trade."""
    start, user_id, until = day_start(now), account.user_id, account.loss_blocked_until
    taken = select(func.count()).where(
        Position.user_id == user_id, col(Position.opened_at) >= start
    )
    return DayState(
        trades=session.exec(taken).one(),
        realized_pnl=realized_pnl(session, user_id, start),
        unrealized_pnl=latent,
        loss_already_blocked=until is not None and now < as_utc(until),
    )


@dataclass(frozen=True)
class AccountState:
    account: PaperAccount
    capital: float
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
        capital=capital_at(account, now),
        day=day_state(session, account, latent, now),
        realized=realized_pnl(session, account.user_id),
        unrealized=latent,
        at_stake=at_stake(positions, prices),
        open_count=len(positions),
    )

"""Compte simule et positions d'un trader : lectures et calculs (docs/API.md, 5.1 et 5.4).

Chaque lecture filtre sur l'utilisateur (#211) : aucune fonction ne lit une ligne
par son seul identifiant.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import case
from sqlmodel import Session, col, func, select

from app.feed.bus import Price
from app.feed.latest import price_unavailable
from app.models import PaperAccount, Position, User
from app.models.base import as_utc
from app.risk.check import PeriodState, Side, position_risk
from app.risk.limits import LimitKind, day_start, next_midnight, period_end, week_start
from app.services.levels import PositionLevels, read_position_levels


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


def capital_at(account: PaperAccount, now: datetime) -> float:
    """Le capital en vigueur. Une hausse en attente dont le minuit est passe s'applique
    ici, sans attendre d'ecriture."""
    due = account.pending_effective_at
    if account.pending_capital is not None and due is not None and now >= as_utc(due):
        return account.pending_capital
    return account.capital


def _week_capital(account: PaperAccount, now: datetime) -> float:
    """Le capital qui sert a la limite de la semaine : jamais plus que celui du debut de la
    semaine. Sinon, declarer plus de capital le mardi soir suffirait pour continuer a perdre
    le mercredi, alors qu'assouplir la limite elle-meme attend lundi."""
    capital = capital_at(account, now)
    if account.week_capital is None or not _in_effect(account.week_capital_until, now):
        return capital
    return min(account.week_capital, capital)


def has_traded(session: Session, user_id: int) -> bool:
    """Le trader a deja ouvert une position, aujourd'hui ou avant."""
    query = select(Position.id).where(Position.user_id == user_id)
    return session.exec(query.limit(1)).first() is not None


def change_capital(session: Session, user_id: int, requested: float, now: datetime) -> PaperAccount:
    """Declare ou change le capital. Une hausse assouplit toutes les limites en % : elle
    attend minuit, comme tout assouplissement (app.risk.limits), et le lundi suivant pour la
    limite de la semaine (_week_capital). Exception : tant que le trader n'a jamais ouvert de
    position, il corrige sa saisie. Une baisse est immediate.
    La transaction est validee par l'appelant, qui a verrouille le compte (lock_user)."""
    account = get_account(session, user_id)
    if account is None:
        account = PaperAccount(user_id=user_id, capital=requested)
    else:
        account.capital = capital_at(account, now)
        account.pending_capital = account.pending_effective_at = None
        traded = has_traded(session, user_id)
        if traded and not _in_effect(account.week_capital_until, now):
            # Premier changement de la semaine : le capital d'avant est celui de son debut.
            account.week_capital = account.capital
            account.week_capital_until = period_end(LimitKind.WEEKLY_LOSS, now)
        if requested > account.capital and traded:
            account.pending_capital, account.pending_effective_at = requested, next_midnight(now)
        else:
            account.capital = requested
    session.add(account)
    return account


def list_open_positions(session: Session, user_id: int) -> Sequence[Position]:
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


def get_open_position(session: Session, user_id: int, position_id: int) -> Position:
    """La position a fermer ou a modifier : 404 si elle n'est pas a ce trader, qu'elle existe
    ou non, et 409 si elle est deja fermee."""
    query = select(Position).where(Position.id == position_id, Position.user_id == user_id)
    position = session.exec(query).one_or_none()
    if position is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Position inconnue")
    if position.status != "open":
        raise HTTPException(status.HTTP_409_CONFLICT, "Position deja fermee")
    return position


def find_by_client_order(session: Session, user_id: int, client_order_id: UUID) -> Position | None:
    """La position que ce trader a deja ouverte avec cet identifiant, fermee depuis ou non."""
    query = select(Position).where(
        Position.user_id == user_id, Position.client_order_id == client_order_id
    )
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


def unrealized_losses(positions: Sequence[Position], prices: Mapping[str, Price]) -> float:
    """Pertes latentes seules, pour la perte du jour (0 ou negatif). Le gain latent d'une
    position n'y compense pas la perte d'une autre : il peut disparaitre a tout moment."""
    return sum(min(0.0, pnl_at(p, _price_of(p, prices))) for p in positions)


def priced_unrealized_losses(positions: Sequence[Position], prices: Mapping[str, Price]) -> float:
    """Pertes latentes des positions dont le prix du moment est connu. Les autres ne
    peuvent que s'y ajouter : une limite atteinte ainsi l'est vraiment."""
    return unrealized_losses([p for p in positions if p.symbol in prices], prices)


def open_positions_value(positions: Sequence[Position], prices: Mapping[str, Price]) -> float:
    """Valeur des positions ouvertes au prix du moment. Achats et ventes s'ajoutent :
    une vente expose autant qu'un achat."""
    return sum(p.quantity * _price_of(p, prices) for p in positions)


def at_stake(open_now: Sequence[PositionLevels], prices: Mapping[str, Price]) -> float:
    """Perte si tous les stops etaient touches, au prix du moment. Sans stop, avec un stop
    ignore, ou une fois le stop depasse, toute la position compte."""
    return sum(
        position_risk(
            replace(
                levels.plan,
                entry_price=_price_of(levels.position, prices),
                stop_price=levels.active["stop_price"],
            )
        ).amount
        for levels in open_now
    )


def realized_by_user(
    session: Session, user_ids: Collection[int], since: datetime | None = None
) -> dict[int, float]:
    """Gain des positions fermees, depuis `since` ou depuis toujours. Un trader sans
    position fermee est absent du resultat."""
    sign = case((col(Position.side) == Side.LONG.value, 1), else_=-1)
    gain = (col(Position.exit_price) - col(Position.entry_price)) * col(Position.quantity) * sign
    query = select(Position.user_id, func.sum(gain)).where(
        col(Position.user_id).in_(user_ids), Position.status == "closed"
    )
    if since is not None:
        query = query.where(col(Position.closed_at) >= since)
    found = session.exec(query.group_by(col(Position.user_id)))
    return {user_id: float(total or 0) for user_id, total in found}


def realized_pnl(session: Session, user_id: int, since: datetime | None = None) -> float:
    return realized_by_user(session, [user_id], since).get(user_id, 0.0)


def build_period_state(
    account: PaperAccount, trades: int, today: float, week: float, losses: float, now: datetime
) -> PeriodState:
    """`today` et `week` : gains realises ; `losses` : pertes latentes."""
    return PeriodState(
        day_trade_count=trades,
        day_realized_pnl=today,
        unrealized_losses=losses,
        day_loss_already_blocked=_in_effect(account.loss_blocked_until, now),
        week_realized_pnl=week,
        week_loss_already_blocked=_in_effect(account.weekly_loss_blocked_until, now),
        week_capital=_week_capital(account, now),
    )


def _in_effect(until: datetime | None, now: datetime) -> bool:
    return until is not None and now < as_utc(until)


def period_state(
    session: Session, account: PaperAccount, losses: float, now: datetime
) -> PeriodState:
    """La journee du trader, de minuit a minuit a Paris, et sa semaine. `losses` : ses
    pertes latentes (unrealized_losses). Une position prise aujourd'hui compte meme
    fermee : fermer ne « rend » pas son trade."""
    start, user_id = day_start(now), account.user_id
    taken = select(func.count()).where(
        Position.user_id == user_id, col(Position.opened_at) >= start
    )
    return build_period_state(
        account,
        session.exec(taken).one(),
        realized_pnl(session, user_id, start),
        realized_pnl(session, user_id, week_start(now)),
        losses,
        now,
    )


@dataclass(frozen=True)
class AccountState:
    account: PaperAccount
    capital: float
    periods: PeriodState
    realized: float
    unrealized: float
    at_stake: float
    open_count: int


def account_state(
    session: Session, account: PaperAccount, prices: Mapping[str, Price], now: datetime
) -> AccountState:
    open_now = read_position_levels(
        session, Position.user_id == account.user_id, Position.status == "open"
    )
    positions = [levels.position for levels in open_now]
    return AccountState(
        account=account,
        capital=capital_at(account, now),
        periods=period_state(session, account, unrealized_losses(positions, prices), now),
        realized=realized_pnl(session, account.user_id),
        unrealized=unrealized_pnl(positions, prices),
        at_stake=at_stake(open_now, prices),
        open_count=len(positions),
    )

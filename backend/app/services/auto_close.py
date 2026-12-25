"""Ferme les positions simulees dont le stop ou l'objectif est atteint (docs/API.md, 5.4).

Appele chaque seconde par le service feed (app/feed/exits.py), pour tous les traders."""

from collections.abc import Iterable
from datetime import UTC, datetime

from sqlmodel import Session, col, or_, select

from app.core.errors import ApiError
from app.core.logging import log
from app.feed.latest import LatestPrices
from app.models import Position
from app.risk.check import Order, Side
from app.risk.exit import ExitReason, exit_reason
from app.services import portfolio
from app.services.gilet import settle


def _reason(position: Position, price: float) -> ExitReason | None:
    order = Order(
        Side(position.side),
        position.quantity,
        position.entry_price,
        position.stop_price,
        position.target_price,
    )
    return exit_reason(order, price)


def _prices_now(prices: LatestPrices, symbols: Iterable[str]) -> dict[str, float]:
    """Prix du moment. Un actif sans prix frais (flux coupe, actif retire) est absent :
    on ne ferme rien sur un vieux prix."""
    found = {}
    for symbol in set(symbols):
        try:
            found[symbol] = prices.fresh([symbol], datetime.now(UTC))[symbol].price
        except ApiError:
            continue
    return found


def close_reached(session: Session, prices: LatestPrices) -> int:
    """Un passage : ferme ce qui doit l'etre et rend le nombre de positions fermees.
    L'echec d'une position n'empeche pas les autres : elle est reprise au passage suivant."""
    query = select(Position).where(
        Position.status == "open",
        Position.mode == "simulation",  # en reel, c'est le courtier qui ferme
        or_(col(Position.stop_price).is_not(None), col(Position.target_price).is_not(None)),
    )
    # Les prix sont lus apres les positions : jamais un prix d'avant l'ouverture.
    waiting = session.exec(query.order_by(col(Position.id))).all()
    now_prices = _prices_now(prices, (p.symbol for p in waiting))
    reached = [
        (p.user_id, p.id, now_prices[p.symbol])
        for p in waiting
        if p.id is not None and p.symbol in now_prices and _reason(p, now_prices[p.symbol])
    ]
    session.rollback()  # la lecture est finie : aucune transaction ouverte entre deux verrous
    return sum(_try_close(session, *position, prices) for position in reached)


def _try_close(
    session: Session, user_id: int, position_id: int, price: float, prices: LatestPrices
) -> bool:
    try:
        return _close(session, user_id, position_id, price, prices)
    except Exception as exc:  # noqa: BLE001 - une position en echec ne retient pas les autres
        session.rollback()
        log.warning("position.auto_close_failed", id=position_id, error=type(exc).__name__)
        return False


def _close(
    session: Session, user_id: int, position_id: int, price: float, prices: LatestPrices
) -> bool:
    """Tout est relu sous le verrou du trader : il a pu fermer lui-meme entre-temps."""
    portfolio.lock_user(session, user_id)
    position = portfolio.find_position(session, user_id, position_id)
    reason = _reason(position, price) if position and position.status == "open" else None
    if position is None or reason is None:
        session.rollback()
        return False
    settle(session, position, price, reason.value, prices, datetime.now(UTC))
    log.info("position.auto_closed", id=position_id, reason=reason.value)
    return True

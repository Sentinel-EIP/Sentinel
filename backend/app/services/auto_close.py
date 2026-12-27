"""Ferme les positions simulees dont le stop ou l'objectif est atteint (docs/API.md, 5.4).

Appele chaque seconde par le service feed (app/feed/position_watch.py), pour tous les traders."""

from datetime import UTC, datetime

from sqlmodel import Session, col, or_

from app.core.logging import log
from app.feed.latest import PriceReader
from app.models import Position
from app.services import portfolio
from app.services.gilet import record_close
from app.services.levels import read_position_levels


def close_triggered_positions(session: Session, price_reader: PriceReader) -> int:
    """Un passage : ferme ce qui doit l'etre et rend le nombre de positions fermees.
    L'echec d'une position n'empeche pas les autres : elle est reprise au passage suivant."""
    waiting = read_position_levels(
        session,
        Position.status == "open",
        Position.mode == "simulation",  # en reel, c'est le courtier qui ferme
        or_(col(Position.stop_price).is_not(None), col(Position.target_price).is_not(None)),
    )
    # Les prix sont lus apres les positions : jamais un prix d'avant l'ouverture. Sans prix du
    # moment (flux coupe, actif retire), rien ne se ferme.
    prices = price_reader.available(
        (levels.position.symbol for levels in waiting), datetime.now(UTC)
    )
    reached = []
    for levels in waiting:
        p, price = levels.position, prices.get(levels.position.symbol)
        if p.id is not None and price is not None and levels.exit_reason(price.price):
            reached.append((p.user_id, p.id, price.price))
    session.rollback()  # la lecture est finie : aucune transaction ouverte entre deux verrous
    return sum(_try_close(session, *position, price_reader) for position in reached)


def _try_close(
    session: Session, user_id: int, position_id: int, price: float, price_reader: PriceReader
) -> bool:
    try:
        return _close(session, user_id, position_id, price, price_reader)
    except Exception as exc:  # noqa: BLE001 - une position en echec ne retient pas les autres
        session.rollback()
        log.warning("position.auto_close_failed", id=position_id, error=type(exc).__name__)
        return False


def _close(
    session: Session, user_id: int, position_id: int, price: float, price_reader: PriceReader
) -> bool:
    """Tout est relu sous le verrou du trader : il a pu fermer lui-meme entre-temps, ou
    changer son stop."""
    portfolio.lock_user(session, user_id)
    found = read_position_levels(
        session,
        Position.id == position_id,
        Position.user_id == user_id,
        Position.status == "open",
    )
    reason = found[0].exit_reason(price) if found else None
    if reason is None:
        session.rollback()
        return False
    record_close(session, found[0].position, price, reason.value, price_reader, datetime.now(UTC))
    log.info("position.auto_closed", id=position_id, reason=reason.value)
    return True

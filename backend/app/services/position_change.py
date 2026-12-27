"""Changer le stop ou l'objectif d'une position ouverte (docs/API.md, 5.4). La regle du
gilet est dans app.risk.stop_change, en fonctions pures."""

from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime

from fastapi import HTTPException, status
from sqlmodel import Session

from app.core.errors import out_of_bounds
from app.feed.latest import LatestPrices
from app.models import PaperAccount, Position, PositionChange
from app.risk.check import Decision, Order, Side
from app.risk.exit import ExitReason, reached
from app.risk.messages import STOP_TOUCHED, already_reached
from app.risk.stop_change import check_new_stop, loosens
from app.services import gilet, loss_block, portfolio
from app.services.amounts import same_amount
from app.services.levels import Held, held_positions
from app.services.pricing import current_prices
from app.services.risk_rules import current_rules

# Les niveaux envoyes par le trader, par nom de champ. None : a retirer.
Levels = Mapping[str, float | None]

CLOSES = {"stop_price": ExitReason.STOP_LOSS, "target_price": ExitReason.TAKE_PROFIT}
REFUSED = {
    Decision.BLOCK: "Changement bloque par vos limites",
    Decision.WARN: "Changement au-dela de vos limites",
}


def change_levels(
    session: Session,
    user_id: int,
    position_id: int,
    sent: Levels,
    acknowledged: bool,
    prices: LatestPrices,
    now: datetime,
) -> Position:
    """Change les niveaux envoyes : tous, ou aucun si l'un d'eux est refuse. Une valeur deja
    en place n'est pas un changement : ni prix demande, ni controle, ni trace."""
    portfolio.lock_user(session, user_id)
    position = portfolio.still_open(session, user_id, position_id)
    [held] = held_positions(session, Position.id == position_id)
    changed = {f: v for f, v in sent.items() if not held.in_place(f, v)}
    if not changed:
        return position
    _refuse_reached(session, position, changed, prices, now)
    new = replace(
        held.order,
        stop_price=changed.get("stop_price", position.stop_price),
        target_price=changed.get("target_price", position.target_price),
    )
    if loosens(held.order, held.stop_moved, new.stop_price):
        _control(session, held, new, acknowledged, prices, now)
    # Eloigner son stop pour ne pas etre sorti est un comportement a risque : l'ancienne
    # valeur reste lisible (#197).
    old = _replaced(position, changed)
    trace = PositionChange(
        user_id=user_id,
        position_id=position_id,
        old_stop_price=old["stop_price"],
        new_stop_price=new.stop_price,
        old_target_price=old["target_price"],
        new_target_price=new.target_price,
        modified_at=now,
    )
    position.stop_price, position.target_price = new.stop_price, new.target_price
    session.add_all([position, trace])
    session.commit()
    session.refresh(position)
    return position


def _replaced(position: Position, changed: Levels) -> dict[str, float | None]:
    """Les niveaux d'avant, gardes a cote des nouveaux. Un niveau ignore renvoye tel quel est
    mis en place : il n'y en avait pas avant."""
    old = {field: getattr(position, field) for field in CLOSES}
    return {f: None if f in changed and same_amount(v, changed[f]) else v for f, v in old.items()}


def _refuse_reached(
    session: Session, position: Position, changed: Levels, prices: LatestPrices, now: datetime
) -> None:
    """422 si un nouveau niveau est deja atteint au prix du moment : il fermerait la position
    aussitot. Le prix d'entree ne compte pas : un stop peut le depasser pour proteger un gain.

    Un niveau que le trader n'envoie pas n'est pas revu : un vieil objectif mal place ne doit
    pas l'empecher de resserrer son stop en urgence."""
    new = {field: level for field, level in changed.items() if level is not None}
    if not new:
        return  # retirer un niveau ne demande pas de prix
    price = current_prices(session, prices, [position.symbol], now)[position.symbol].price
    for field, level in new.items():
        if reached(Side(position.side), CLOSES[field], level, price):
            raise out_of_bounds(field, already_reached(price))


def _control(
    session: Session,
    held: Held,
    new: Order,
    acknowledged: bool,
    prices: LatestPrices,
    now: datetime,
) -> None:
    """Un stop eloigne ou retire repasse par le gilet : 409 s'il le refuse. `new` : la
    position avec ses nouveaux niveaux."""
    position, user_id = held.position, held.position.user_id
    account = session.get_one(PaperAccount, user_id)  # sans capital, pas de position
    positions = portfolio.open_positions(session, user_id)
    # La perte latente compte dans la perte du jour : tous les prix doivent etre frais.
    now_prices = current_prices(session, prices, [p.symbol for p in positions], now)
    price = now_prices[position.symbol]
    if held.exit_reason(price.price) is ExitReason.STOP_LOSS:
        # La position se ferme dans la seconde : eloigner son stop maintenant, c'est l'ignorer.
        raise HTTPException(status.HTTP_409_CONFLICT, STOP_TOUCHED)
    losses = portfolio.unrealized_losses(positions, now_prices)
    day = portfolio.day_state(session, account, losses, now)
    capital = portfolio.capital_at(account, now)
    rules = current_rules(session, user_id, now)
    result = check_new_stop(new, rules, day, capital, now)
    if result.decision is Decision.OK or (result.decision is Decision.WARN and acknowledged):
        return
    check = gilet.check_json(result, new.entry_price, price.ts)
    reached_now = loss_block.to_note(rules, day, capital, now)
    if reached_now and loss_block.note(session, user_id, prices, now, now_prices):
        session.commit()  # la limite touchee bloque jusqu'au bout, meme si le prix remonte
    raise gilet.refusal(check, REFUSED)

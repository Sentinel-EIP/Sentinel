"""Changer le stop ou l'objectif d'une position ouverte (docs/API.md, 5.4). La regle du
gilet est dans app.risk.stop_change, en fonctions pures."""

from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime

from fastapi import HTTPException, status
from sqlmodel import Session

from app.core.errors import invalid_field
from app.feed.latest import PriceReader
from app.models import PaperAccount, Position, PositionChange
from app.risk.check import Decision, PositionPlan, Side
from app.risk.exit import ExitReason, level_reached
from app.risk.messages import STOP_TOUCHED, level_reached_message
from app.risk.stop_change import allows_bigger_loss, check_new_stop
from app.services import gilet, loss_block, portfolio
from app.services.amounts import same_amount
from app.services.levels import PositionLevels, read_position_levels
from app.services.pricing import require_current_prices
from app.services.risk_rules import current_rules

# Les niveaux envoyes par le trader, par nom de champ. None : a retirer.
Levels = Mapping[str, float | None]

EXIT_REASON_BY_FIELD = {"stop_price": ExitReason.STOP_LOSS, "target_price": ExitReason.TAKE_PROFIT}
REFUSAL_MESSAGES = {
    Decision.BLOCK: "Changement bloque par vos limites",
    Decision.WARN: "Changement au-dela de vos limites",
}


def change_levels(
    session: Session,
    user_id: int,
    position_id: int,
    sent: Levels,
    acknowledged: bool,
    price_reader: PriceReader,
    now: datetime,
) -> Position:
    """Change les niveaux envoyes : tous, ou aucun si l'un d'eux est refuse. Une valeur deja
    en place n'est pas un changement : ni prix demande, ni controle, ni trace."""
    portfolio.lock_user(session, user_id)
    position = portfolio.get_open_position(session, user_id, position_id)
    [levels] = read_position_levels(session, Position.id == position_id)
    changed = {f: v for f, v in sent.items() if not levels.in_place(f, v)}
    if not changed:
        return position
    _refuse_reached(session, position, changed, price_reader, now)
    new = replace(
        levels.plan,
        stop_price=changed.get("stop_price", position.stop_price),
        target_price=changed.get("target_price", position.target_price),
    )
    if allows_bigger_loss(levels.plan, levels.stop_moved, new.stop_price):
        _check_wider_stop(session, levels, new, acknowledged, price_reader, now)
    # Eloigner son stop pour ne pas etre sorti est un comportement a risque : l'ancienne
    # valeur reste lisible (#197).
    old = _previous_levels(position, changed)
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


def _previous_levels(position: Position, changed: Levels) -> dict[str, float | None]:
    """Les niveaux d'avant, gardes a cote des nouveaux. Un niveau ignore renvoye tel quel est
    mis en place : il n'y en avait pas avant."""
    old = {field: getattr(position, field) for field in EXIT_REASON_BY_FIELD}
    return {f: None if f in changed and same_amount(v, changed[f]) else v for f, v in old.items()}


def _refuse_reached(
    session: Session, position: Position, changed: Levels, price_reader: PriceReader, now: datetime
) -> None:
    """422 si un nouveau niveau est deja atteint au prix du moment : il fermerait la position
    aussitot. Le prix d'entree ne compte pas : un stop peut le depasser pour proteger un gain.

    Un niveau que le trader n'envoie pas n'est pas revu : un vieil objectif mal place ne doit
    pas l'empecher de resserrer son stop en urgence."""
    new = {field: level for field, level in changed.items() if level is not None}
    if not new:
        return  # retirer un niveau ne demande pas de prix
    price = require_current_prices(session, price_reader, [position.symbol], now)[
        position.symbol
    ].price
    for field, level in new.items():
        if level_reached(Side(position.side), EXIT_REASON_BY_FIELD[field], level, price):
            raise invalid_field(field, level_reached_message(price))


def _check_wider_stop(
    session: Session,
    levels: PositionLevels,
    new: PositionPlan,
    acknowledged: bool,
    price_reader: PriceReader,
    now: datetime,
) -> None:
    """Un stop eloigne ou retire repasse par le gilet : 409 s'il le refuse. `new` : la
    position avec ses nouveaux niveaux."""
    position, user_id = levels.position, levels.position.user_id
    account = session.get_one(PaperAccount, user_id)  # sans capital, pas de position
    positions = portfolio.list_open_positions(session, user_id)
    # La perte latente compte dans la perte du jour : tous les prix doivent etre frais.
    prices = require_current_prices(session, price_reader, [p.symbol for p in positions], now)
    price = prices[position.symbol]
    if levels.exit_reason(price.price) is ExitReason.STOP_LOSS:
        # La position se ferme dans la seconde : eloigner son stop maintenant, c'est l'ignorer.
        raise HTTPException(status.HTTP_409_CONFLICT, STOP_TOUCHED)
    losses = portfolio.unrealized_losses(positions, prices)
    periods = portfolio.period_state(session, account, losses, now)
    capital = portfolio.capital_at(account, now)
    rules = current_rules(session, user_id, now)
    result = check_new_stop(new, rules, periods, capital, now)
    if result.decision is Decision.OK or (result.decision is Decision.WARN and acknowledged):
        return
    check = gilet.check_json(result, new.entry_price, price.ts)
    reached_now = loss_block.blocks_to_record(rules, periods, capital, now)
    if reached_now and loss_block.record_blocks(session, user_id, price_reader, now, prices):
        session.commit()  # la limite touchee bloque jusqu'au bout, meme si le prix remonte
    raise gilet.refusal(check, REFUSAL_MESSAGES)

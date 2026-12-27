"""Retient une limite de perte touchee, meme si personne n'ouvre Sentinel a ce moment-la
(docs/API.md, 5.2). Appele chaque seconde par le service feed (app/feed/position_watch.py)."""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime

from sqlmodel import Session, col, select

from app.core.logging import log
from app.feed.bus import Price
from app.feed.latest import PriceReader
from app.models import PaperAccount, Position
from app.risk.limits import day_start, week_start
from app.services import loss_block, portfolio
from app.services.pricing import available_prices
from app.services.risk_rules import rule_states_by_user


def record_reached_limits(session: Session, price_reader: PriceReader) -> int:
    """Un passage : note les blocages des traders dont la perte vient d'atteindre une limite,
    et rend leur nombre. L'echec d'un trader n'empeche pas les autres.

    Tout est lu en quelques requetes pour l'ensemble des traders, sans verrou. Le service
    `loss_block.record_blocks` relit ensuite celui qui semble touche, sous son verrou."""
    now = datetime.now(UTC)
    positions = session.exec(select(Position).where(Position.status == "open")).all()
    observed_prices = available_prices(session, price_reader, {p.symbol for p in positions}, now)
    reached = _users_at_limit(session, _unrealized_losses_by_user(positions, observed_prices), now)
    session.rollback()  # la lecture est finie : aucune transaction ouverte entre deux verrous
    # Une chute touche beaucoup de traders a la fois, et les noter un par un prend plus d'une
    # seconde : tous sont juges a l'instant et aux prix de la lecture, pas a ceux d'apres.
    return sum(
        _try_record(session, user_id, price_reader, now, observed_prices) for user_id in reached
    )


def _unrealized_losses_by_user(
    positions: Sequence[Position], observed_prices: Mapping[str, Price]
) -> dict[int, float]:
    """Perte latente de chaque trader qui en a une."""
    held: defaultdict[int, list[Position]] = defaultdict(list)
    for position in positions:
        held[position.user_id].append(position)
    losses = {
        uid: portfolio.priced_unrealized_losses(mine, observed_prices) for uid, mine in held.items()
    }
    return {uid: loss for uid, loss in losses.items() if loss < 0}


def _users_at_limit(session: Session, losses: Mapping[int, float], now: datetime) -> list[int]:
    if not losses:
        return []
    rules = rule_states_by_user(session, losses, now)
    today = portfolio.realized_by_user(session, losses, day_start(now))
    week = portfolio.realized_by_user(session, losses, week_start(now))
    accounts = select(PaperAccount).where(col(PaperAccount.user_id).in_(losses))
    reached = []
    for account in session.exec(accounts.order_by(col(PaperAccount.user_id))):
        uid = account.user_id
        periods = portfolio.build_period_state(
            account, 0, today.get(uid, 0.0), week.get(uid, 0.0), losses[uid], now
        )
        current = {kind: state.current for kind, state in rules[uid].items()}
        if loss_block.blocks_to_record(current, periods, portfolio.capital_at(account, now), now):
            reached.append(uid)
    return reached


def _try_record(
    session: Session,
    user_id: int,
    price_reader: PriceReader,
    now: datetime,
    observed_prices: Mapping[str, Price],
) -> bool:
    try:
        recorded = loss_block.record_blocks(session, user_id, price_reader, now, observed_prices)
        session.commit()
    except Exception as exc:  # noqa: BLE001 - un trader en echec ne retient pas les autres
        session.rollback()
        log.warning("risk.loss_block_failed", user_id=user_id, error=type(exc).__name__)
        return False
    if recorded:
        log.info("risk.loss_blocked", user_id=user_id)
    return recorded

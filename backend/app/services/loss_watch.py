"""Retient une limite de perte touchee, meme si personne n'ouvre Sentinel a ce moment-la
(docs/API.md, 5.2). Appele chaque seconde par le service feed (app/feed/exits.py)."""

from collections import defaultdict
from datetime import UTC, datetime

from sqlmodel import Session, col, select

from app.core.logging import log
from app.feed.latest import LatestPrices
from app.models import PaperAccount, Position
from app.risk.limits import day_start, week_start
from app.services import loss_block, portfolio
from app.services.pricing import available_prices
from app.services.risk_rules import states_of


def note_reached(session: Session, prices: LatestPrices) -> int:
    """Un passage : note les blocages des traders dont la perte vient d'atteindre une limite,
    et rend leur nombre. L'echec d'un trader n'empeche pas les autres.

    Tout est lu en quelques requetes pour l'ensemble des traders, sans verrou. Le service
    `loss_block.note` relit ensuite celui qui semble touche, sous son verrou."""
    reached = _reached(session, prices, datetime.now(UTC))
    session.rollback()  # la lecture est finie : aucune transaction ouverte entre deux verrous
    return sum(_try_note(session, user_id, prices) for user_id in reached)


def _latent_losses(session: Session, prices: LatestPrices, now: datetime) -> dict[int, float]:
    """Perte latente de chaque trader qui en a une."""
    held: defaultdict[int, list[Position]] = defaultdict(list)
    for position in session.exec(select(Position).where(Position.status == "open")):
        held[position.user_id].append(position)
    symbols = {p.symbol for positions in held.values() for p in positions}
    found = available_prices(session, prices, symbols, now)
    losses = {uid: portfolio.sure_losses(positions, found) for uid, positions in held.items()}
    return {uid: loss for uid, loss in losses.items() if loss < 0}


def _reached(session: Session, prices: LatestPrices, now: datetime) -> list[int]:
    losses = _latent_losses(session, prices, now)
    if not losses:
        return []
    rules = states_of(session, losses, now)
    today = portfolio.realized_by_user(session, losses, day_start(now))
    week = portfolio.realized_by_user(session, losses, week_start(now))
    accounts = select(PaperAccount).where(col(PaperAccount.user_id).in_(losses))
    reached = []
    for account in session.exec(accounts.order_by(col(PaperAccount.user_id))):
        uid = account.user_id
        day = portfolio.to_day_state(
            account, 0, today.get(uid, 0.0), week.get(uid, 0.0), losses[uid], now
        )
        current = {kind: state.current for kind, state in rules[uid].items()}
        if loss_block.to_note(current, day, portfolio.capital_at(account, now), now):
            reached.append(uid)
    return reached


def _try_note(session: Session, user_id: int, prices: LatestPrices) -> bool:
    try:
        noted = loss_block.note(session, user_id, prices, datetime.now(UTC))
        session.commit()
    except Exception as exc:  # noqa: BLE001 - un trader en echec ne retient pas les autres
        session.rollback()
        log.warning("risk.loss_block_failed", user_id=user_id, error=type(exc).__name__)
        return False
    if noted:
        log.info("risk.loss_blocked", user_id=user_id)
    return noted

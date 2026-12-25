"""Le blocage par la perte du jour, annonce jusqu'a minuit, tient jusqu'a minuit
(docs/API.md, 5.2) : le noter, une fois la limite touchee."""

from datetime import datetime

from sqlalchemy import update
from sqlmodel import Session, col

from app.core.errors import ApiError
from app.feed.latest import LatestPrices
from app.models import PaperAccount
from app.risk.check import DayState, blocked_until
from app.risk.limits import EPSILON, LimitKind, Rule
from app.services import portfolio
from app.services.pricing import current_prices
from app.services.risk_rules import rule_states


def to_note(rule: Rule, day: DayState, capital: float, now: datetime) -> bool:
    """La perte du jour bloque, et rien ne le retient encore."""
    until = blocked_until(LimitKind.DAILY_LOSS, rule, day, capital, now)
    return until is not None and not day.loss_already_blocked


def note_if_reached(
    session: Session, user_id: int, loss_pct: float, prices: LatestPrices, now: datetime
) -> bool:
    """`note`, seulement si cette perte du jour atteint la limite : l'affichage du compte ne
    prend pas de verrou pour rien."""
    rule = rule_states(session, user_id, now)[LimitKind.DAILY_LOSS].current
    return loss_pct >= rule.value - EPSILON and note(session, user_id, prices, now)


def note(session: Session, user_id: int, prices: LatestPrices, now: datetime) -> bool:
    """Note le blocage si la limite est vraiment touchee. Vrai s'il vient d'etre note :
    l'appelant valide la transaction.

    Tout est relu sous le verrou du compte : une position fermee pendant la lecture
    compterait deux fois (latente, puis realisee) et bloquerait a tort jusqu'a minuit.
    Sans prix du moment, seule la perte realisee compte : un vieux prix ne doit pas
    decider d'un blocage qui ne se leve plus."""
    session.flush()
    session.expire_all()
    portfolio.lock_user(session, user_id)
    account = portfolio.get_account(session, user_id)
    if account is None:
        return False
    positions = portfolio.open_positions(session, user_id)
    try:
        now_prices = current_prices(session, prices, [p.symbol for p in positions], now)
        losses = portfolio.unrealized_losses(positions, now_prices)
    except ApiError:
        losses = 0.0
    day = portfolio.day_state(session, account, losses, now)
    capital = portfolio.capital_at(account, now)
    rule = rule_states(session, user_id, now)[LimitKind.DAILY_LOSS].current
    if not to_note(rule, day, capital, now):
        return False
    session.exec(
        update(PaperAccount)
        .where(col(PaperAccount.user_id) == user_id)
        .values(loss_blocked_until=blocked_until(LimitKind.DAILY_LOSS, rule, day, capital, now))
    )
    return True

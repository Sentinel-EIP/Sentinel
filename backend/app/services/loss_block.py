"""Un blocage par la perte du jour ou de la semaine tient jusqu'a l'heure annoncee
(docs/API.md, 5.2) : le noter, une fois la limite touchee."""

from collections.abc import Mapping
from datetime import datetime

from sqlalchemy import update
from sqlmodel import Session, col

from app.feed.bus import Price
from app.feed.latest import LatestPrices
from app.models import PaperAccount
from app.risk.check import DayState, blocked_until
from app.risk.limits import LimitKind, Rule
from app.services import portfolio
from app.services.pricing import available_prices
from app.services.risk_rules import current_rules

# Chaque limite de perte, et la colonne de paper_accounts qui retient son blocage.
COLUMNS = {
    LimitKind.DAILY_LOSS: "loss_blocked_until",
    LimitKind.WEEKLY_LOSS: "weekly_loss_blocked_until",
}


def to_note(
    rules: Mapping[LimitKind, Rule], day: DayState, capital: float, now: datetime
) -> dict[str, datetime]:
    """Les blocages que rien ne retient encore : colonne et fin du blocage. Vide sinon."""
    ends = {
        column: blocked_until(kind, rules[kind], day, capital, now)
        for kind, column in COLUMNS.items()
        if not day.already_blocked(kind)
    }
    return {column: end for column, end in ends.items() if end is not None}


def note(
    session: Session,
    user_id: int,
    prices: LatestPrices,
    now: datetime,
    seen: Mapping[str, Price] | None = None,
) -> bool:
    """Note les blocages dont la limite est vraiment touchee. Vrai s'il y en a un nouveau :
    l'appelant valide la transaction.

    Le compte et les positions sont relus sous le verrou : une position fermee pendant la
    lecture compterait deux fois (latente, puis realisee) et bloquerait a tort jusqu'au bout.
    `seen` : les prix qui ont montre la perte. Relus ici, ils ont pu remonter, et le blocage
    deja annonce au trader ne serait pas retenu.
    Une position sans prix du moment ne compte pas : un vieux prix ne doit pas decider
    d'un blocage qui ne se leve plus. Flux coupe, seule la perte realisee reste."""
    session.flush()
    session.expire_all()
    portfolio.lock_user(session, user_id)
    account = portfolio.get_account(session, user_id)
    if account is None:
        return False
    positions = portfolio.open_positions(session, user_id)
    if seen is None:
        seen = available_prices(session, prices, [p.symbol for p in positions], now)
    losses = portfolio.sure_losses(positions, seen)
    day = portfolio.day_state(session, account, losses, now)
    capital = portfolio.capital_at(account, now)
    found = to_note(current_rules(session, user_id, now), day, capital, now)
    if not found:
        return False
    session.exec(update(PaperAccount).where(col(PaperAccount.user_id) == user_id).values(**found))
    return True

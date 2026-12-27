"""Un blocage par la perte du jour ou de la semaine tient jusqu'a l'heure annoncee
(docs/API.md, 5.2) : le noter, une fois la limite touchee."""

from collections.abc import Mapping
from datetime import datetime

from sqlalchemy import update
from sqlmodel import Session, col

from app.feed.bus import Price
from app.feed.latest import PriceReader
from app.models import PaperAccount
from app.risk.check import PeriodState, blocked_until
from app.risk.limits import LimitKind, Rule
from app.services import portfolio
from app.services.pricing import available_prices
from app.services.risk_rules import current_rules

# Chaque limite de perte, et la colonne de paper_accounts qui retient son blocage.
BLOCKED_UNTIL_COLUMNS = {
    LimitKind.DAILY_LOSS: "loss_blocked_until",
    LimitKind.WEEKLY_LOSS: "weekly_loss_blocked_until",
}


def blocks_to_record(
    rules: Mapping[LimitKind, Rule], periods: PeriodState, capital: float, now: datetime
) -> dict[str, datetime]:
    """Les blocages que rien ne retient encore : colonne et fin du blocage. Vide sinon."""
    ends = {
        column: blocked_until(kind, rules[kind], periods, capital, now)
        for kind, column in BLOCKED_UNTIL_COLUMNS.items()
        if not periods.already_blocked(kind)
    }
    return {column: end for column, end in ends.items() if end is not None}


def record_blocks(
    session: Session,
    user_id: int,
    price_reader: PriceReader,
    now: datetime,
    observed_prices: Mapping[str, Price] | None = None,
) -> bool:
    """Note les blocages dont la limite est vraiment touchee. Vrai s'il y en a un nouveau :
    l'appelant valide la transaction.

    Le compte et les positions sont relus sous le verrou : une position fermee pendant la
    lecture compterait deux fois (latente, puis realisee) et bloquerait a tort jusqu'au bout.
    `observed_prices` : les prix qui ont montre la perte. Relus ici, ils ont pu remonter, et le
    blocage deja annonce au trader ne serait pas retenu.
    Une position sans prix du moment ne compte pas : un vieux prix ne doit pas decider
    d'un blocage qui ne se leve plus. Flux coupe, seule la perte realisee reste."""
    session.flush()
    session.expire_all()
    portfolio.lock_user(session, user_id)
    account = portfolio.get_account(session, user_id)
    if account is None:
        return False
    positions = portfolio.list_open_positions(session, user_id)
    if observed_prices is None:
        observed_prices = available_prices(
            session, price_reader, [p.symbol for p in positions], now
        )
    losses = portfolio.priced_unrealized_losses(positions, observed_prices)
    periods = portfolio.period_state(session, account, losses, now)
    capital = portfolio.capital_at(account, now)
    found = blocks_to_record(current_rules(session, user_id, now), periods, capital, now)
    if not found:
        return False
    session.exec(update(PaperAccount).where(col(PaperAccount.user_id) == user_id).values(**found))
    return True

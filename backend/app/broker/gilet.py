"""Le gilet pare-balles applique au compte MT5 (docs/API.md, 8.4). Les regles sont celles de
la simulation (app.risk, en fonctions pures) et les limites aussi : seuls changent le capital,
les prix et les pertes, qui viennent du courtier, en devise du compte."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlmodel import Session, col, func, select

from app.broker.accounts import account_id_of
from app.broker.messages import QuoteIn
from app.broker.positions import list_open
from app.broker.valuation import closing_price, unrealized_pnl
from app.feed.latest import price_unavailable
from app.models import Mt5Account, Mt5Closure, Mt5Position
from app.models.base import as_utc
from app.risk.check import PeriodState
from app.risk.limits import day_start, week_start
from app.services.loss_block import blocks_to_record
from app.services.risk_rules import current_rules


@dataclass(frozen=True)
class Mt5Risk:
    """Le compte MT5 vu par le gilet. `capital` peut etre nul ou negatif : compte vide."""

    capital: float
    periods: PeriodState
    exposed: float  # valeur des positions ouvertes, en devise du compte
    open_count: int


def _realized(session: Session, account_id: int, since: datetime) -> float:
    query = select(func.sum(Mt5Closure.pnl)).where(
        Mt5Closure.account_id == account_id, col(Mt5Closure.closed_at) >= since
    )
    return float(session.exec(query).one() or 0)


def _trades_since(session: Session, account_id: int, since: datetime) -> int:
    """Positions prises depuis `since`, fermees ou non, depuis Sentinel ou non."""
    query = select(func.count()).where(
        Mt5Position.account_id == account_id, col(Mt5Position.opened_at) >= since
    )
    return session.exec(query).one()


def _same_period(kept_since: datetime | None, start: datetime) -> bool:
    return kept_since is not None and as_utc(kept_since) == start


def _starting_capital(balance: float, realized: float, kept: float | None) -> float:
    """Le solde du debut de la periode : celui du moment, sans ce qui a ete gagne ou perdu
    depuis. `kept` : celui retenu au premier message de la periode. Comme en simulation, un
    retrait compte tout de suite ; un depot attend la periode suivante, sinon verser de
    l'argent effacerait une limite touchee."""
    now = round(balance - realized, 8)
    return now if kept is None else min(kept, now)


def loss_blocked(session: Session, user_id: int, now: datetime) -> tuple[bool, bool]:
    """Un blocage du jour, de la semaine, est-il en cours sur un des comptes MT5 du trader ?
    Relier un autre compte ne permet pas de continuer a perdre."""
    query = select(Mt5Account).where(Mt5Account.user_id == user_id)
    accounts = session.exec(query).all()

    def running(until: datetime | None) -> bool:
        return until is not None and now < as_utc(until)

    return (
        any(running(a.loss_blocked_until) for a in accounts),
        any(running(a.weekly_loss_blocked_until) for a in accounts),
    )


def read_risk(
    session: Session,
    account: Mt5Account,
    balance: float,
    quotes: Mapping[str, QuoteIn],
    now: datetime,
) -> Mt5Risk:
    """La journee, la semaine et le capital du compte. Une position ouverte sans prix : 503,
    jamais une perte comptee pour zero."""
    positions = list_open(session, account_id_of(account))
    for p in positions:
        if p.broker_symbol not in quotes:
            raise price_unavailable(p.broker_symbol)
    return _risk(session, account, balance, positions, quotes, now)


def _risk(
    session: Session,
    account: Mt5Account,
    balance: float,
    positions: Sequence[Mt5Position],
    quotes: Mapping[str, QuoteIn],
    now: datetime,
) -> Mt5Risk:
    aid, day, week = account_id_of(account), day_start(now), week_start(now)
    today, this_week = _realized(session, aid, day), _realized(session, aid, week)
    kept_today = account.day_capital if _same_period(account.day_start, day) else None
    kept_this_week = account.week_capital if _same_period(account.week_start, week) else None
    week_capital = _starting_capital(balance, this_week, kept_this_week)
    day_blocked, week_blocked = loss_blocked(session, account.user_id, now)
    valued = [(p, quotes[p.broker_symbol]) for p in positions]
    return Mt5Risk(
        capital=_starting_capital(balance, today, kept_today),
        periods=PeriodState(
            day_trade_count=_trades_since(session, aid, day),
            day_realized_pnl=today,
            # Un gain latent ne compense pas la perte d'une autre position (app.risk.check).
            unrealized_losses=sum(min(0.0, unrealized_pnl(p, q)) for p, q in valued),
            day_loss_already_blocked=day_blocked,
            week_realized_pnl=this_week,
            week_loss_already_blocked=week_blocked,
            week_capital=week_capital if week_capital > 0 else None,
        ),
        exposed=sum(p.quantity * closing_price(p, q) * q.account_rate for p, q in valued),
        open_count=len(positions),
    )


def watch(
    session: Session,
    account: Mt5Account,
    balance: float,
    quotes: Mapping[str, QuoteIn],
    now: datetime,
) -> bool:
    """A chaque message complet de l'EA : retient le capital du debut du jour et de la semaine,
    puis une limite de perte touchee, meme si personne ne regarde Sentinel. Vrai si un blocage
    commence. L'appelant tient le verrou du trader et valide la transaction."""
    positions = list_open(session, account_id_of(account))
    # Sans son prix, la perte d'une position ne peut que s'ajouter aux autres : une limite
    # atteinte sans elle l'est vraiment.
    priced = [p for p in positions if p.broker_symbol in quotes]
    risk = _risk(session, account, balance, priced, quotes, now)
    if risk.capital <= 0:
        return False
    day, week = day_start(now), week_start(now)
    if not _same_period(account.day_start, day):
        account.day_start, account.day_capital = day, risk.capital
    if not _same_period(account.week_start, week):
        account.week_start, account.week_capital = week, risk.periods.week_capital
    rules = current_rules(session, account.user_id, now)
    found = blocks_to_record(rules, risk.periods, risk.capital, now)
    for column, until in found.items():
        setattr(account, column, until)
    session.add(account)
    return bool(found)

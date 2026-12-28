"""Le gilet pare-balles applique au compte MT5 (docs/API.md, 8.4). Les regles sont celles de
la simulation (app.risk, en fonctions pures) et les limites aussi : seuls changent le capital,
les prix et les pertes, qui viennent du courtier, en devise du compte."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import ColumnElement, case
from sqlmodel import Session, col, func, select

from app.broker.accounts import account_id_of
from app.broker.live import LiveState
from app.broker.messages import QuoteIn
from app.broker.positions import Reading, list_open
from app.broker.valuation import closing_price, unrealized_pnl
from app.feed.latest import price_unavailable
from app.models import Mt5Account, Mt5Closure, Mt5Position
from app.models.base import as_utc
from app.risk.check import PeriodState
from app.risk.limits import day_start, week_start
from app.services.amounts import same_amount
from app.services.loss_block import blocks_to_record
from app.services.risk_rules import current_rules


@dataclass(frozen=True)
class Mt5Risk:
    """Le compte MT5 vu par le gilet. `capital` peut etre nul ou negatif : compte vide."""

    capital: float
    periods: PeriodState
    exposed: float  # valeur des positions ouvertes, en devise du compte
    open_count: int


@dataclass(frozen=True)
class _Realized:
    """Le resultat des fermetures connues, frais deduits."""

    total: float
    week: float
    day: float


def _realized(session: Session, account_id: int, week: datetime, day: datetime) -> _Realized:
    def since(start: datetime) -> ColumnElement[float]:
        return func.sum(case((col(Mt5Closure.closed_at) >= start, Mt5Closure.pnl), else_=0))

    query = select(func.sum(Mt5Closure.pnl), since(week), since(day)).where(
        Mt5Closure.account_id == account_id
    )
    total, this_week, today = session.exec(query).one()
    return _Realized(float(total or 0), float(this_week or 0), float(today or 0))


def _trades_since(session: Session, account_id: int, since: datetime) -> int:
    """Positions prises depuis `since`, fermees ou non, depuis Sentinel ou non."""
    query = select(func.count()).where(
        Mt5Position.account_id == account_id, col(Mt5Position.opened_at) >= since
    )
    return session.exec(query).one()


def _same_period(kept_since: datetime | None, start: datetime) -> bool:
    return kept_since is not None and as_utc(kept_since) == start


@dataclass(frozen=True)
class _Balance:
    amount: float
    # Faux : une fermeture manque. Le solde a deja bouge, sans qu'on sache pourquoi.
    explained: bool
    # Verse depuis le dernier message complet, donc a une heure inconnue.
    deposit: float


def _starting_capital(
    balance: _Balance, realized: float, losses: float, kept: float | None
) -> float:
    """Le solde du debut de la periode : celui du moment, sans ce qui a ete gagne ou perdu
    depuis. `kept` : celui retenu au premier message complet de la periode. Comme en
    simulation, un retrait compte tout de suite ; un depot attend la periode suivante, sinon
    verser de l'argent effacerait une limite touchee."""
    now = round(balance.amount - realized, 8)
    if kept is not None:
        return min(kept, now) if balance.explained else kept
    # Verse pendant que MetaTrader etait ferme. Si le compte perd deja, ce depot cacherait
    # une partie de la perte : dans le doute, il attend.
    return round(now - balance.deposit, 8) if realized + losses < 0 else now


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


def read_risk(session: Session, account: Mt5Account, state: LiveState, now: datetime) -> Mt5Risk:
    """La journee, la semaine et le capital du compte. Une position ouverte sans prix : 503,
    jamais une perte comptee pour zero."""
    positions = list_open(session, account_id_of(account))
    for p in positions:
        if p.broker_symbol not in state.quotes:
            raise price_unavailable(p.broker_symbol)
    balance = _Balance(state.balance, explained=state.history_complete, deposit=0)
    return _risk(session, account, balance, positions, state.quotes, now)


def _risk(
    session: Session,
    account: Mt5Account,
    balance: _Balance,
    positions: Sequence[Mt5Position],
    quotes: Mapping[str, QuoteIn],
    now: datetime,
) -> Mt5Risk:
    aid, day, week = account_id_of(account), day_start(now), week_start(now)
    realized = _realized(session, aid, week, day)
    valued = [(p, quotes[p.broker_symbol]) for p in positions]
    # Un gain latent ne compense pas la perte d'une autre position (app.risk.check).
    losses = sum(min(0.0, unrealized_pnl(p, q)) for p, q in valued)
    kept_today = account.day_capital if _same_period(account.day_start, day) else None
    kept_this_week = account.week_capital if _same_period(account.week_start, week) else None
    week_capital = _starting_capital(balance, realized.week, losses, kept_this_week)
    day_blocked, week_blocked = loss_blocked(session, account.user_id, now)
    return Mt5Risk(
        capital=_starting_capital(balance, realized.day, losses, kept_today),
        periods=PeriodState(
            day_trade_count=_trades_since(session, aid, day),
            day_realized_pnl=realized.day,
            unrealized_losses=losses,
            day_loss_already_blocked=day_blocked,
            week_realized_pnl=realized.week,
            week_loss_already_blocked=week_blocked,
            week_capital=week_capital if week_capital > 0 else None,
        ),
        exposed=sum(p.quantity * closing_price(p, q) * q.account_rate for p, q in valued),
        open_count=len(positions),
    )


def watch(
    session: Session,
    account: Mt5Account,
    amount: float,
    quotes: Mapping[str, QuoteIn],
    reading: Reading,
    complete: bool,
    now: datetime,
) -> bool:
    """A chaque message de l'EA : retient le capital du debut du jour et de la semaine, puis une
    limite de perte touchee, meme si personne ne regarde Sentinel. Vrai si un blocage commence.
    L'appelant tient le verrou du trader et valide la transaction.

    Message incomplet : les pertes deja connues suffisent parfois a toucher une limite. Mais
    aucun capital n'est retenu, car le solde ne s'explique pas encore. Et s'il a monte sans
    raison connue, la fermeture qui manque est peut-etre un gain : on attend de le savoir."""
    aid, day, week = account_id_of(account), day_start(now), week_start(now)
    funding = round(amount - _realized(session, aid, week, day).total, 8)
    deposit = 0.0 if account.funding is None else max(0.0, funding - account.funding)
    if not complete and (deposit > 0 or not _same_period(account.day_start, day)):
        return False
    # Sans son prix, ou dans le doute, la perte d'une position ne peut que s'ajouter aux
    # autres : une limite atteinte sans elle l'est vraiment.
    doubtful = {p.position_id for p in (*reading.missing, *reading.unsure)}
    sure = [
        p
        for p in list_open(session, aid)
        if p.broker_symbol in quotes and p.position_id not in doubtful
    ]
    balance = _Balance(amount, explained=complete, deposit=deposit)
    risk = _risk(session, account, balance, sure, quotes, now)
    if risk.capital <= 0:
        return False
    if complete:
        _keep_capital(account, risk, funding, day, week)
    rules = current_rules(session, account.user_id, now)
    found = blocks_to_record(rules, risk.periods, risk.capital, now)
    for column, until in found.items():
        setattr(account, column, until)
    session.add(account)
    return bool(found)


def _keep_capital(
    account: Mt5Account, risk: Mt5Risk, funding: float, day: datetime, week: datetime
) -> None:
    if not same_amount(account.funding, funding):
        account.funding = funding
    if not _same_period(account.day_start, day):
        account.day_start, account.day_capital = day, risk.capital
    if not _same_period(account.week_start, week):
        account.week_start, account.week_capital = week, risk.periods.week_capital

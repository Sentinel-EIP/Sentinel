"""Le verdict du gilet sur une position a prendre chez le courtier (docs/API.md, 8.5)."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from fastapi import HTTPException, status
from redis import Redis
from sqlmodel import Session, select

from app.broker import accounts, gilet, live
from app.broker.messages import QuoteIn
from app.broker.symbols import sentinel_symbol
from app.core.errors import ApiError, invalid_field
from app.feed.latest import price_unavailable
from app.models import Asset, Mt5Account
from app.risk.check import (
    CheckResult,
    PositionPlan,
    Side,
    check_new_position,
    daily_loss_limit_used,
)
from app.risk.limits import LimitKind
from app.services.gilet import MAX_AMOUNT
from app.services.risk_rules import current_rules

# Marche ferme ou flux du courtier coupe : pas de decision sur un vieux prix.
QUOTE_MAX_AGE = timedelta(seconds=60)


@dataclass(frozen=True)
class Mt5Request:
    broker_symbol: str
    side: Side
    quantity: float  # en unites de l'actif, jamais en lots
    stop_price: float | None
    target_price: float | None


@dataclass(frozen=True)
class Mt5Verdict:
    account: Mt5Account
    state: live.LiveState
    symbol: str  # l'actif de Sentinel
    entry_price: float
    price_ts: datetime
    result: CheckResult
    risk_limit_pct: float
    daily_loss_limit_used: float


def mt5_disconnected() -> ApiError:
    return ApiError(
        status.HTTP_409_CONFLICT,
        "mt5_disconnected",
        "MetaTrader n'est pas connecte : ouvrez-le et verifiez Sentinel Bridge",
    )


def ready_state(session: Session, redis: Redis, user_id: int, now: datetime) -> live.LiveState:
    """L'etat du moment, ou 409 : sans lui, ni solde, ni pertes, ni prix pour decider."""
    state = live.read_state(redis, user_id)
    if state is None or not state.connected(now):
        raise mt5_disconnected()
    if not state.history_complete:
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "mt5_syncing",
            "Lecture de vos pertes de la semaine en cours, reessayez dans un instant",
        )
    return state


def _entry(side: Side, quote: QuoteIn) -> float:
    """On achete au prix d'achat du courtier (ask), et on vend a son prix de vente (bid)."""
    return quote.ask if side is Side.LONG else quote.bid


def check_request(
    session: Session, redis: Redis, user_id: int, request: Mt5Request, now: datetime
) -> Mt5Verdict:
    """Le verdict au prix du courtier. N'ecrit rien."""
    state = ready_state(session, redis, user_id, now)
    account = accounts.current_account(session, user_id)
    if account is None:  # supprime entre-temps
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session terminee")
    assets = session.exec(select(Asset).where(Asset.is_active == True)).all()  # noqa: E712
    symbol = sentinel_symbol(request.broker_symbol, assets)
    if symbol is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, f"{request.broker_symbol} n'est pas suivi par Sentinel"
        )
    quote = state.quotes.get(request.broker_symbol)
    if quote is None or now - quote.ts > QUOTE_MAX_AGE:
        raise price_unavailable(request.broker_symbol)
    risk = gilet.read_risk(session, account, state.balance, state.quotes, now)
    if risk.capital <= 0:
        raise HTTPException(status.HTTP_409_CONFLICT, "Le solde du compte MT5 est vide")
    entry, rules = _entry(request.side, quote), current_rules(session, user_id, now)
    # Quantite x taux de change : tous les montants du moteur sortent en devise du compte.
    in_account_currency = request.quantity * quote.account_rate
    plan = PositionPlan(
        request.side, in_account_currency, entry, request.stop_price, request.target_price
    )
    result = check_new_position(plan, rules, risk.periods, risk.capital, now, risk.exposed)
    if result.amount_at_risk >= MAX_AMOUNT:
        raise invalid_field("quantity", "Montant en jeu trop grand, reduisez la quantite")
    return Mt5Verdict(
        account=account,
        state=state,
        symbol=symbol,
        entry_price=entry,
        price_ts=quote.ts,
        result=result,
        risk_limit_pct=rules[LimitKind.RISK_PER_TRADE].value,
        daily_loss_limit_used=daily_loss_limit_used(
            rules[LimitKind.DAILY_LOSS], risk.periods, risk.capital
        ),
    )

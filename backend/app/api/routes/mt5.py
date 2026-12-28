"""MetaTrader 5 vu par l'application : relier son terminal, lire son compte et ses positions
(docs/API.md, partie 8). L'Expert Advisor, lui, passe par /bridge (routes/bridge.py)."""

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Query, status
from pydantic import BaseModel
from sqlmodel import select

from app.api.deps import CurrentUser, SessionDep, user_id_of
from app.broker import accounts, live, pairing
from app.broker.messages import QuoteIn
from app.broker.positions import list_positions
from app.broker.symbols import sentinel_symbol
from app.broker.valuation import closing_price, unrealized_pnl
from app.core.config import get_settings
from app.core.redis import RedisDep
from app.models import Asset, Mt5Position
from app.models.base import as_utc
from app.risk.check import Side
from app.services import audit
from app.services.portfolio import lock_user

router = APIRouter(prefix="/mt5", tags=["mt5"])


class PairingCodeOut(BaseModel):
    code: str
    expires_at: datetime


class Mt5AccountOut(BaseModel):
    account_type: Literal["demo", "real", "contest"]
    margin_mode: Literal["hedging", "netting"]
    trade_allowed: bool
    currency: str
    balance: float
    equity: float


class BridgeOut(BaseModel):
    paired: bool
    paired_at: datetime | None
    connected: bool  # MetaTrader a parle depuis moins de 10 secondes
    last_seen_at: datetime | None
    # Les pertes de la semaine sont toutes connues. Faux pendant les premieres secondes.
    history_complete: bool
    # Faux : l'envoi d'ordres est coupe sur ce serveur, l'app n'a pas a le proposer.
    orders_enabled: bool
    account: Mt5AccountOut | None  # dernier etat connu


class Mt5PositionOut(BaseModel):
    position_id: int
    broker_symbol: str
    symbol: str | None  # l'actif de Sentinel, None s'il ne le suit pas
    side: Side
    quantity: float
    entry_price: float
    stop_price: float | None
    target_price: float | None
    from_sentinel: bool
    status: Literal["open", "closed"]
    opened_at: datetime
    current_price: float | None  # position ouverte seulement
    pnl: float | None  # en devise du compte : latent si ouverte, realise si fermee
    currency: str
    closed_at: datetime | None
    exit_price: float | None
    close_reason: Literal["stop_loss", "take_profit", "manual", "stop_out"] | None


@router.post("/pairing-code", response_model=PairingCodeOut, status_code=status.HTTP_201_CREATED)
def create_pairing_code(user: CurrentUser, redis: RedisDep) -> PairingCodeOut:
    """Un code a saisir dans MetaTrader, valable 10 minutes et une seule fois. Le pont deja
    relie continue de marcher tant que ce code n'a pas servi."""
    code = pairing.create_code(redis, user_id_of(user))
    return PairingCodeOut(code=code, expires_at=datetime.now(UTC) + pairing.CODE_LIFETIME)


@router.get("/bridge", response_model=BridgeOut)
def bridge(user: CurrentUser, session: SessionDep, redis: RedisDep) -> BridgeOut:
    """L'etat du pont et du compte MT5. A relire chaque seconde pour le suivre en direct."""
    uid = user_id_of(user)
    found = pairing.active_bridge(session, uid)
    state = live.read_state(redis, uid) if found else None
    return BridgeOut(
        paired=found is not None,
        paired_at=as_utc(found.paired_at) if found else None,
        connected=state is not None and state.connected(datetime.now(UTC)),
        last_seen_at=state.received_at if state else None,
        history_complete=state is not None and state.history_complete,
        orders_enabled=get_settings().MT5_ORDERS_ENABLED,
        account=Mt5AccountOut.model_validate(state, from_attributes=True) if state else None,
    )


@router.delete("/bridge", status_code=status.HTTP_204_NO_CONTENT)
def revoke(user: CurrentUser, session: SessionDep, redis: RedisDep) -> None:
    """Deconnecte MetaTrader : son jeton et un code en attente ne servent plus."""
    uid = user_id_of(user)
    pairing.cancel_code(redis, uid)
    lock_user(session, uid)
    if pairing.active_bridge(session, uid) is not None:
        pairing.revoke_bridge(session, redis, uid, datetime.now(UTC))
        audit.record(session, "mt5_revoked", uid)
        session.commit()


def _position_out(
    row: Mt5Position, currency: str, quotes: Mapping[str, QuoteIn], assets: Sequence[Asset]
) -> Mt5PositionOut:
    quote = quotes.get(row.broker_symbol) if row.status == "open" else None
    fields = row.model_dump(exclude={"id", "account_id", "opened_at", "closed_at", "pnl"})
    return Mt5PositionOut(
        **fields,
        symbol=sentinel_symbol(row.broker_symbol, assets),
        currency=currency,
        opened_at=as_utc(row.opened_at),
        closed_at=as_utc(row.closed_at) if row.closed_at else None,
        current_price=closing_price(row, quote) if quote else None,
        pnl=unrealized_pnl(row, quote) if quote else row.pnl,
    )


@router.get("/positions", response_model=list[Mt5PositionOut])
def positions(
    user: CurrentUser,
    session: SessionDep,
    redis: RedisDep,
    status: Literal["open", "closed"] | None = None,
    limit: int = Query(50, ge=1, le=500),
) -> list[Mt5PositionOut]:
    """Les positions du compte MT5, prises depuis Sentinel ou non, les plus recentes d'abord."""
    uid = user_id_of(user)
    account = accounts.current_account(session, uid)
    if account is None:
        return []
    state = live.read_state(redis, uid)
    quotes = state.quotes if state else {}
    assets = session.exec(select(Asset)).all()
    rows = list_positions(session, accounts.account_id_of(account), status, limit)
    return [_position_out(row, account.currency, quotes, assets) for row in rows]

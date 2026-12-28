"""Envoyer un ordre au courtier et le suivre (docs/API.md, 8.6). Sentinel ne trade jamais
seul : chaque ordre part d'un clic du trader."""

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel
from sqlmodel import col, select

from app.api.deps import CurrentUser, SessionDep, user_id_of
from app.api.routes.mt5_gilet import Mt5OrderIn
from app.broker import live, orders
from app.broker.orders import OrderStatus
from app.broker.symbols import sentinel_symbol
from app.core.redis import RedisDep
from app.models import Asset, Mt5Order
from app.models.base import as_utc
from app.risk.check import Side

router = APIRouter(prefix="/mt5", tags=["mt5"])


class Mt5OrderPlaceIn(Mt5OrderIn):
    client_order_id: UUID
    acknowledge_warnings: bool = False


class Mt5OrderOut(BaseModel):
    client_order_id: UUID
    broker_symbol: str
    symbol: str
    side: Side
    quantity: float  # demandee
    stop_price: float | None
    target_price: float | None
    entry_price: float  # prix du courtier au moment du controle
    status: OrderStatus
    created_at: datetime
    expires_at: datetime
    # Execute : ce que le courtier a vraiment fait.
    position_id: int | None
    filled_quantity: float | None
    filled_price: float | None
    filled_at: datetime | None
    # Refuse : par qui, et pourquoi.
    rejected_by: Literal["broker", "sentinel"] | None
    reason: str | None
    message: str | None


class Mt5SymbolOut(BaseModel):
    broker_symbol: str
    symbol: str
    # En unites, jamais en lots.
    quantity_min: float
    quantity_max: float
    quantity_step: float
    digits: int
    bid: float | None
    ask: float | None
    price_ts: datetime | None


def _order_out(order: Mt5Order, now: datetime) -> Mt5OrderOut:
    dates = {"created_at", "expires_at", "filled_at"}
    fields = {k: getattr(order, k) for k in Mt5OrderOut.model_fields if k not in dates}
    return Mt5OrderOut.model_validate(
        fields
        | {
            "status": orders.status_at(order, now),
            "created_at": as_utc(order.created_at),
            "expires_at": as_utc(order.expires_at),
            "filled_at": as_utc(order.filled_at) if order.filled_at else None,
        }
    )


@router.post("/orders", response_model=Mt5OrderOut, status_code=status.HTTP_201_CREATED)
def place(
    body: Mt5OrderPlaceIn, user: CurrentUser, session: SessionDep, redis: RedisDep
) -> Mt5OrderOut:
    """Envoie un ordre au marche, si le gilet l'accepte. Comptes demo seulement.

    La reponse ne dit pas encore si le courtier l'a execute : relire l'ordre jusqu'a
    `filled`, `rejected`, `expired` ou `unknown`."""
    now = datetime.now(UTC)
    order = orders.place_order(
        session,
        redis,
        user_id_of(user),
        body.to_request(),
        body.client_order_id,
        body.acknowledge_warnings,
        now,
    )
    return _order_out(order, now)


@router.get("/orders", response_model=list[Mt5OrderOut])
def recent_orders(
    user: CurrentUser, session: SessionDep, limit: int = Query(50, ge=1, le=500)
) -> list[Mt5OrderOut]:
    """Les ordres envoyes depuis Sentinel, les plus recents d'abord."""
    query = select(Mt5Order).where(Mt5Order.user_id == user_id_of(user))
    rows = session.exec(query.order_by(col(Mt5Order.id).desc()).limit(limit)).all()
    now = datetime.now(UTC)
    return [_order_out(row, now) for row in rows]


@router.get("/orders/{client_order_id}", response_model=Mt5OrderOut)
def one_order(client_order_id: UUID, user: CurrentUser, session: SessionDep) -> Mt5OrderOut:
    """Ou en est cet ordre. 404 : Sentinel ne l'a jamais enregistre, rien n'est parti."""
    order = orders.find_order(session, user_id_of(user), client_order_id)
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ordre inconnu")
    return _order_out(order, datetime.now(UTC))


@router.get("/symbols", response_model=list[Mt5SymbolOut])
def symbols(user: CurrentUser, session: SessionDep, redis: RedisDep) -> list[Mt5SymbolOut]:
    """Les actifs de Sentinel que ce courtier propose, avec les quantites qu'il accepte."""
    uid = user_id_of(user)
    state = live.read_state(redis, uid)
    assets: Sequence[Asset] = session.exec(select(Asset).where(col(Asset.is_active))).all()
    found = []
    for s in live.read_symbols(redis, uid):
        symbol = sentinel_symbol(s.broker_symbol, assets)
        if symbol is None:
            continue
        quote = state.quotes.get(s.broker_symbol) if state else None
        found.append(
            Mt5SymbolOut(
                broker_symbol=s.broker_symbol,
                symbol=symbol,
                quantity_min=round(s.volume_min * s.contract_size, 8),
                quantity_max=round(s.volume_max * s.contract_size, 8),
                quantity_step=round(s.volume_step * s.contract_size, 8),
                digits=s.digits,
                bid=quote.bid if quote else None,
                ask=quote.ask if quote else None,
                price_ts=quote.ts if quote else None,
            )
        )
    return found

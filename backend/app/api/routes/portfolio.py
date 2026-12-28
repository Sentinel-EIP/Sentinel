"""Compte simule et positions du trader (docs/API.md, 5.1 et 5.4)."""

from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Annotated, Literal, Self

from fastapi import APIRouter, Body, HTTPException, Path, Query, status
from pydantic import AfterValidator, BaseModel, Field, model_validator

from app.api import examples
from app.api.deps import CurrentUser, SessionDep, user_id_of
from app.api.routes.gilet import Level, OrderIn, StrictIn, as_stored
from app.feed.bus import Price
from app.feed.latest import PriceReaderDep
from app.models import PaperAccount, Position
from app.models.base import as_utc
from app.risk.check import Side, day_loss_pct, week_loss_pct
from app.risk.limits import paris_date, week_start
from app.services import gilet, loss_block, portfolio, position_change
from app.services.levels import read_position_levels
from app.services.pricing import last_known_prices
from app.services.risk_rules import current_rules

router = APIRouter(prefix="/portfolio", tags=["portfolio"])

# INTEGER en base : au-dela, PostgreSQL refuse la requete (500 au lieu de 422).
PositionId = Annotated[int, Path(ge=-(2**31), le=2**31 - 1)]


class AccountIn(StrictIn):
    capital: Annotated[
        float,
        Field(ge=0.01, le=1e9, allow_inf_nan=False, examples=[examples.CAPITAL]),
        AfterValidator(as_stored),
    ]


class TodayOut(BaseModel):
    date: date
    trades: int
    loss_pct: float
    open_positions: int


class WeekOut(BaseModel):
    start: date  # le lundi
    loss_pct: float


class PendingCapitalOut(BaseModel):
    capital: float
    effective_at: datetime


class AccountOut(BaseModel):
    capital: float
    currency: str
    equity: float  # capital + gains realises + gains latents
    realized_pnl: float
    unrealized_pnl: float
    today: TodayOut
    week: WeekOut
    pending: PendingCapitalOut | None  # hausse de capital qui attend minuit
    at_stake: float  # perte si tous les stops etaient touches, au prix du moment


class CloseIn(StrictIn):
    """Rien a envoyer : ignorer `quantity` vendrait tout a qui demande d'en vendre une partie."""


class LevelsIn(StrictIn):
    stop_price: Level | None = None
    target_price: Level | None = None
    acknowledge_warnings: bool = False

    @model_validator(mode="after")
    def something_to_change(self) -> Self:
        if not self.sent():
            raise ValueError("indiquez stop_price ou target_price")
        return self

    def sent(self) -> dict[str, float | None]:
        """Les niveaux presents dans la demande, None pour ceux a retirer."""
        return self.model_dump(include={"stop_price", "target_price"}, exclude_unset=True)


class PositionOut(BaseModel):
    id: int
    symbol: str
    side: Side
    quantity: float
    entry_price: float
    stop_price: float | None
    target_price: float | None
    opened_at: datetime
    status: Literal["open", "closed"]
    mode: Literal["simulation", "real"]
    current_price: float | None  # position ouverte seulement
    pnl: float | None  # latent si ouverte, realise si fermee ; None sans prix connu
    pnl_pct: float | None  # en % de la valeur de la position a l'entree
    closed_at: datetime | None
    exit_price: float | None
    close_reason: Literal["stop_loss", "take_profit", "manual", "stop_out"] | None


def _pending(account: PaperAccount, now: datetime) -> PendingCapitalOut | None:
    requested, due = account.pending_capital, account.pending_effective_at
    if requested is None or due is None or now >= as_utc(due):
        return None
    return PendingCapitalOut(capital=requested, effective_at=as_utc(due))


def _account_out(state: portfolio.AccountState, now: datetime) -> AccountOut:
    capital = state.capital
    return AccountOut(
        capital=capital,
        currency=state.account.currency,
        equity=capital + state.realized + state.unrealized,
        realized_pnl=state.realized,
        unrealized_pnl=state.unrealized,
        today=TodayOut(
            date=paris_date(now),
            trades=state.periods.day_trade_count,
            loss_pct=day_loss_pct(state.periods, capital),
            open_positions=state.open_count,
        ),
        week=WeekOut(
            start=paris_date(week_start(now)), loss_pct=week_loss_pct(state.periods, capital)
        ),
        pending=_pending(state.account, now),
        at_stake=state.at_stake,
    )


def _position_out(position: Position, prices: Mapping[str, Price]) -> PositionOut:
    live = prices.get(position.symbol) if position.status == "open" else None
    price = live.price if live else position.exit_price
    pnl = portfolio.pnl_at(position, price) if price is not None else None
    fields = position.model_dump(exclude={"user_id", "opened_at", "closed_at", "client_order_id"})
    return PositionOut(
        **fields,
        opened_at=as_utc(position.opened_at),
        closed_at=as_utc(position.closed_at) if position.closed_at else None,
        current_price=live.price if live else None,
        pnl=pnl,
        pnl_pct=portfolio.pnl_pct(position, pnl) if pnl is not None else None,
    )


def _read_account(
    session: SessionDep, account: PaperAccount, price_reader: PriceReaderDep, now: datetime
) -> portfolio.AccountState:
    # Lues une seule fois : une position ouverte entre deux lectures n'aurait pas de prix.
    open_now = read_position_levels(
        session, Position.user_id == account.user_id, Position.status == "open"
    )
    prices = last_known_prices(session, price_reader, [o.position.symbol for o in open_now])
    return portfolio.account_state(session, account, open_now, prices, now)


@router.get("/account", response_model=AccountOut)
def account(user: CurrentUser, session: SessionDep, price_reader: PriceReaderDep) -> AccountOut:
    """Le compte simule. 404 tant que le trader n'a pas declare son capital."""
    now, uid = datetime.now(UTC), user_id_of(user)
    found = portfolio.get_account(session, uid)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Capital non declare")
    state = _read_account(session, found, price_reader, now)
    # Une perte affichee au-dela d'une limite est une perte constatee : elle bloque.
    if loss_block.blocks_to_record(
        current_rules(session, uid, now), state.periods, state.capital, now
    ):
        loss_block.record_blocks(session, uid, price_reader, now)
        session.commit()
        state = _read_account(session, found, price_reader, now)
    return _account_out(state, now)


@router.put("/account", response_model=AccountOut)
def declare_capital(
    body: AccountIn, user: CurrentUser, session: SessionDep, price_reader: PriceReaderDep
) -> AccountOut:
    """Declare ou change le capital, base de calcul des limites. Refuse (409) tant
    qu'une position est ouverte. Une hausse attend minuit, sauf avant la toute premiere position :
    `pending` dit alors quand."""
    uid = user_id_of(user)
    portfolio.lock_user(session, uid)
    if portfolio.list_open_positions(session, uid):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Fermez vos positions avant de changer de capital"
        )
    now = datetime.now(UTC)
    found = portfolio.change_capital(session, uid, body.capital, now)
    # Une baisse fait monter la perte en % : la limite qu'elle fait toucher est retenue, que le
    # trader regarde ses limites ou non avant de remonter son capital.
    loss_block.record_blocks(session, uid, price_reader, now)
    session.commit()
    session.refresh(found)
    return _account_out(_read_account(session, found, price_reader, now), now)


@router.get("/positions", response_model=list[PositionOut])
def positions(
    user: CurrentUser,
    session: SessionDep,
    price_reader: PriceReaderDep,
    status: Literal["open", "closed"] | None = None,
    limit: int = Query(50, ge=1, le=500),
) -> list[PositionOut]:
    """Ses positions, les plus recentes d'abord, avec le gain latent des ouvertes."""
    found = portfolio.list_positions(session, user_id_of(user), status, limit)
    prices = last_known_prices(
        session, price_reader, [p.symbol for p in found if p.status == "open"]
    )
    return [_position_out(p, prices) for p in found]


@router.post("/positions", response_model=PositionOut, status_code=status.HTTP_201_CREATED)
def open_position(
    body: Annotated[OrderIn, Body(openapi_examples=examples.POSITIONS)],
    user: CurrentUser,
    session: SessionDep,
    price_reader: PriceReaderDep,
) -> PositionOut:
    """Ouvre une position simulee au prix du moment, si le gilet l'accepte.

    409 `risk_blocked` : une limite en mode bloquer est depassee. 409 `risk_warning` :
    renvoyer la demande avec `acknowledge_warnings` si le trader confirme. Le controle
    complet est dans `details`. Un `client_order_id` protege du double clic."""
    position = gilet.open_position(
        session,
        user_id_of(user),
        body.to_request(),
        body.acknowledge_warnings,
        price_reader,
        datetime.now(UTC),
        body.client_order_id,
    )
    return _position_out(position, last_known_prices(session, price_reader, [position.symbol]))


@router.patch("/positions/{position_id}", response_model=PositionOut)
def change_levels(
    position_id: PositionId,
    body: Annotated[LevelsIn, Body(openapi_examples=examples.LEVELS)],
    user: CurrentUser,
    session: SessionDep,
    price_reader: PriceReaderDep,
) -> PositionOut:
    """Change le stop ou l'objectif d'une position ouverte. Un champ absent ne change pas, `null`
    retire le niveau : `{"target_price": null}`.

    Resserrer le stop et changer l'objectif marchent toujours, meme pendant un blocage.
    Eloigner ou retirer le stop repasse par le gilet : memes 409 qu'a l'ouverture."""
    position = position_change.change_levels(
        session,
        user_id_of(user),
        position_id,
        body.sent(),
        body.acknowledge_warnings,
        price_reader,
        datetime.now(UTC),
    )
    return _position_out(position, last_known_prices(session, price_reader, [position.symbol]))


@router.post("/positions/{position_id}/close", response_model=PositionOut)
def close_position(
    position_id: PositionId,
    user: CurrentUser,
    session: SessionDep,
    price_reader: PriceReaderDep,
    body: Annotated[CloseIn | None, Body(openapi_examples=examples.CLOSE)] = None,
) -> PositionOut:
    """Ferme toute la position au prix du moment. Marche toujours, meme pendant un blocage."""
    position = gilet.close_position(
        session, user_id_of(user), position_id, price_reader, datetime.now(UTC)
    )
    return _position_out(position, {})

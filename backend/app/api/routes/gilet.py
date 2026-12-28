"""Gilet pare-balles : les limites du trader, le controle d'une position et son journal
(docs/API.md, 5.2, 5.3 et 5.5)."""

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Body, Query
from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from sqlmodel import col, select

from app.api import examples
from app.api.deps import CurrentUser, SessionDep, user_id_of
from app.core.errors import invalid_field
from app.feed.latest import PriceReaderDep
from app.models import RiskCheck
from app.risk.check import Decision, PeriodState, Side, StopIssue, blocked_until, limit_reached
from app.risk.limits import BOUNDS, PERIOD_KINDS, LimitKind, Mode, Rule, RuleState
from app.services import evaluation, gilet, loss_block, portfolio, risk_rules
from app.services.market import Symbol
from app.services.pricing import last_known_prices

router = APIRouter(prefix="/risk", tags=["gilet"])


def as_stored(value: float) -> float:
    """La base garde 8 decimales : arrondir d'abord, pour controler ce qui sera enregistre.
    Un stop a 999,999999999 y devient 1 000, le prix d'entree : il ne protege de rien."""
    return round(value, 8)


# Bornes techniques : 8 decimales et 12 chiffres avant la virgule en base.
Level = Annotated[float, Field(ge=1e-8, le=1e9, allow_inf_nan=False), AfterValidator(as_stored)]
Quantity = Annotated[float, Field(ge=1e-8, le=1e6, allow_inf_nan=False), AfterValidator(as_stored)]


class PendingOut(BaseModel):
    value: float
    mode: Mode
    effective_at: datetime


class RuleOut(BaseModel):
    kind: LimitKind
    value: float
    mode: Mode
    reached: bool  # limite du jour ou de la semaine atteinte, quel que soit son mode
    blocking: bool  # atteinte, en mode bloquer : aucune position ne s'ouvre
    blocked_until: datetime | None
    pending: PendingOut | None


class StrictIn(BaseModel):
    """Une demande du trader. Un champ inconnu est refuse (422) : ignorer « stopPrice », ecrit
    a la place de « stop_price », ouvrirait une position sans stop sans que personne le voie."""

    model_config = ConfigDict(extra="forbid")


class RuleIn(StrictIn):
    value: float = Field(allow_inf_nan=False)
    mode: Mode


class OrderIn(StrictIn):
    """Le meme corps pour controler (/risk/check) et pour ouvrir (/portfolio/positions)."""

    symbol: Symbol
    side: Side
    quantity: Quantity = Field(description="En unites de l'actif : 0.05 = 0,05 BTC, pas des lots")
    stop_price: Level | None = None
    target_price: Level | None = None
    acknowledge_warnings: bool = Field(
        False,
        description="Le trader a vu les avertissements et confirme. Sans effet dans /risk/check",
    )
    client_order_id: UUID | None = Field(
        None,
        description="Choisi par le front, un par position a ouvrir : renvoyer le meme rend la "
        "position deja ouverte au lieu d'en ouvrir une seconde. Sans effet dans /risk/check",
    )

    def to_request(self) -> gilet.PositionRequest:
        return gilet.PositionRequest(
            self.symbol, self.side, self.quantity, self.stop_price, self.target_price
        )


class ViolationOut(BaseModel):
    kind: LimitKind
    mode: Mode
    limit: float
    value: float
    unblocks_at: datetime | None
    message: str


class CheckOut(BaseModel):
    decision: Decision
    entry_price: float
    price_ts: datetime
    amount_at_risk: float
    risk_pct: float
    reward_risk_ratio: float | None
    stop_issue: StopIssue | None
    violations: list[ViolationOut]


class PointOut(BaseModel):
    code: str
    message: str


class EvaluatedCheckOut(CheckOut):
    """Le controle, plus l'evaluation de la position (docs/API.md, 5.8)."""

    risk_score: int | None  # 0 (faible) a 100 (fort) ; None sans donnees de marche
    pros: list[PointOut]
    cons: list[PointOut]
    confidence: float | None
    reliability: float | None
    model_version: str


class JournalOut(BaseModel):
    id: int
    created_at: datetime
    position_id: int | None  # None : la position n'a pas ete ouverte
    symbol: str
    side: Side
    quantity: float
    entry_price: float
    stop_price: float | None
    target_price: float | None
    decision: Decision
    amount_at_risk: float
    risk_pct: float
    violations: list[ViolationOut]
    acknowledged_warnings: bool


def _rule_out(
    kind: LimitKind, state: RuleState, periods: PeriodState, capital: float, now: datetime
) -> RuleOut:
    rule, pending = state.current, state.pending
    is_period_limit = kind in PERIOD_KINDS
    until = blocked_until(kind, rule, periods, capital, now) if is_period_limit else None
    return RuleOut(
        kind=kind,
        value=rule.value,
        mode=rule.mode,
        reached=is_period_limit and limit_reached(kind, rule, periods, capital),
        blocking=until is not None,
        blocked_until=until,
        pending=PendingOut(**pending.rule.__dict__, effective_at=pending.effective_at)
        if pending
        else None,
    )


def _read_periods_and_capital(
    session: SessionDep, user_id: int, price_reader: PriceReaderDep, now: datetime
) -> tuple[PeriodState, float]:
    """La journee, la semaine et le capital. Sans capital declare, aucune position n'existe."""
    account = portfolio.get_account(session, user_id)
    if account is None:
        return PeriodState(day_trade_count=0, day_realized_pnl=0, unrealized_losses=0), 1.0
    positions = portfolio.list_open_positions(session, user_id)
    prices = last_known_prices(session, price_reader, [p.symbol for p in positions])
    losses = portfolio.unrealized_losses(positions, prices)
    periods = portfolio.period_state(session, account, losses, now)
    return periods, portfolio.capital_at(account, now)


@router.get("/rules", response_model=list[RuleOut])
def rules(user: CurrentUser, session: SessionDep, price_reader: PriceReaderDep) -> list[RuleOut]:
    """Les limites en vigueur, leur etat du jour et les changements en attente."""
    now, uid = datetime.now(UTC), user_id_of(user)
    periods, capital = _read_periods_and_capital(session, uid, price_reader, now)
    states = risk_rules.rule_states(session, uid, now)
    current = {kind: state.current for kind, state in states.items()}
    if loss_block.blocks_to_record(current, periods, capital, now):
        loss_block.record_blocks(session, uid, price_reader, now)
        session.commit()
        # Relu meme si rien n'est note : une position a pu se fermer pendant la lecture.
        periods, capital = _read_periods_and_capital(session, uid, price_reader, now)
    return [_rule_out(kind, state, periods, capital, now) for kind, state in states.items()]


@router.put("/rules/{kind}", response_model=RuleOut)
def change_rule(
    kind: LimitKind,
    body: Annotated[RuleIn, Body(openapi_examples=examples.RULES)],
    user: CurrentUser,
    session: SessionDep,
    price_reader: PriceReaderDep,
) -> RuleOut:
    """Regle une limite. Durcir s'applique tout de suite, assouplir au minuit suivant
    (heure de Paris), ou au lundi suivant pour la perte de la semaine : `pending` dit
    alors quand."""
    bounds = BOUNDS[kind]
    if not bounds.accepts(body.value):
        message = f"Entre {bounds.minimum:g} et {bounds.maximum:g}, par pas de {bounds.step:g}"
        raise invalid_field("value", message)
    now, uid = datetime.now(UTC), user_id_of(user)
    portfolio.lock_user(session, uid)
    # Avant d'enregistrer : une erreur ici ne laisse pas un changement a moitie annonce.
    periods, capital = _read_periods_and_capital(session, uid, price_reader, now)
    rule = Rule(bounds.snap(body.value), body.mode)
    state = risk_rules.change_rule(session, uid, kind, rule, now)
    if kind in loss_block.BLOCKED_UNTIL_COLUMNS:
        loss_block.record_blocks(session, uid, price_reader, now)
        # Relu meme si rien n'est note : le prix a pu remonter depuis la premiere lecture, et
        # la reponse annoncerait un blocage qui n'existe pas.
        periods, capital = _read_periods_and_capital(session, uid, price_reader, now)
    session.commit()
    return _rule_out(kind, state, periods, capital, now)


@router.post("/check", response_model=EvaluatedCheckOut)
def check(
    body: Annotated[OrderIn, Body(openapi_examples=examples.ORDERS)],
    user: CurrentUser,
    session: SessionDep,
    price_reader: PriceReaderDep,
) -> Any:
    """Le verdict du gilet et l'evaluation de la position, pendant que le trader la
    prepare. N'ouvre rien et n'ecrit rien au journal."""
    now, uid, request = datetime.now(UTC), user_id_of(user), body.to_request()
    verdict = gilet.check_request(session, uid, request, price_reader, now)
    if verdict.must_record_loss_block:
        loss_block.record_blocks(session, uid, price_reader, now, verdict.prices)
        # Refait sous le verrou, que le blocage soit retenu ou non : une position fermee
        # pendant la premiere lecture y comptait deux fois, latente puis realisee.
        verdict = gilet.check_request(session, uid, request, price_reader, now)
        session.commit()
    evaluated = evaluation.evaluate_request(session, request, verdict, now)
    return evaluated.__dict__ | verdict.as_json()


@router.get("/checks", response_model=list[JournalOut])
def journal(
    user: CurrentUser, session: SessionDep, limit: int = Query(50, ge=1, le=500)
) -> Sequence[RiskCheck]:
    """Chaque controle fait a l'ouverture d'une position, refusee ou non, le plus recent d'abord."""
    query = (
        select(RiskCheck)
        .where(RiskCheck.user_id == user_id_of(user))
        .order_by(col(RiskCheck.created_at).desc(), col(RiskCheck.id).desc())
        .limit(limit)
    )
    return session.exec(query).all()

"""Le gilet pare-balles sur le compte MT5 (docs/API.md, 8.4 et 8.5). Les limites se reglent au
meme endroit que celles de la simulation (/risk/rules) ; les pertes sont comptees a part."""

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from app.api.deps import CurrentUser, SessionDep, user_id_of
from app.api.routes.gilet import EvaluatedCheckOut, RuleOut, StrictIn, rule_out
from app.api.routes.portfolio import TodayOut, WeekOut
from app.broker import accounts, live
from app.broker.check import Mt5Request, Mt5Verdict, check_request
from app.broker.gilet import read_risk
from app.broker.messages import BrokerSymbol, Price, Quantity
from app.core.redis import RedisDep
from app.risk.check import Side, day_loss_pct, week_loss_pct
from app.risk.evaluation import Evaluation, evaluate
from app.risk.limits import paris_date, week_start
from app.services.evaluation import read_market
from app.services.gilet import check_json
from app.services.risk_rules import rule_states

router = APIRouter(prefix="/mt5", tags=["mt5"])


class Mt5LimitsOut(BaseModel):
    capital: float  # solde du debut de la journee
    currency: str
    history_complete: bool  # faux : pertes encore incompletes
    today: TodayOut
    week: WeekOut
    rules: list[RuleOut]


class Mt5OrderIn(StrictIn):
    broker_symbol: BrokerSymbol
    side: Side
    quantity: Quantity
    stop_price: Price | None = None
    target_price: Price | None = None

    def to_request(self) -> Mt5Request:
        return Mt5Request(
            self.broker_symbol, self.side, self.quantity, self.stop_price, self.target_price
        )


@router.get("/limits", response_model=Mt5LimitsOut)
def limits(user: CurrentUser, session: SessionDep, redis: RedisDep) -> Mt5LimitsOut:
    """Les limites du trader et ou il en est sur MT5, d'apres le dernier message recu."""
    now, uid = datetime.now(UTC), user_id_of(user)
    account, state = accounts.current_account(session, uid), live.read_state(redis, uid)
    if account is None or state is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Aucun compte MT5 connecte")
    risk = read_risk(session, account, state, now)
    # Compte vide : aucun pourcentage n'a de sens, et aucune position n'est possible.
    capital = max(risk.capital, 0.01)
    return Mt5LimitsOut(
        capital=risk.capital,
        currency=account.currency,
        history_complete=state.history_complete,
        today=TodayOut(
            date=paris_date(now),
            trades=risk.periods.day_trade_count,
            loss_pct=day_loss_pct(risk.periods, capital),
            open_positions=risk.open_count,
        ),
        week=WeekOut(
            start=paris_date(week_start(now)), loss_pct=week_loss_pct(risk.periods, capital)
        ),
        rules=[
            rule_out(kind, rule, risk.periods, capital, now)
            for kind, rule in rule_states(session, uid, now).items()
        ],
    )


def _evaluation(
    session: SessionDep, request: Mt5Request, verdict: Mt5Verdict, now: datetime
) -> Evaluation:
    stop = request.stop_price
    return evaluate(
        verdict.result,
        None if stop is None else abs(verdict.entry_price - stop),
        verdict.risk_limit_pct,
        verdict.daily_loss_limit_used,
        read_market(session, verdict.symbol, now),
    )


@router.post("/check", response_model=EvaluatedCheckOut)
def check(body: Mt5OrderIn, user: CurrentUser, session: SessionDep, redis: RedisDep) -> Any:
    """Le verdict du gilet et l'evaluation, au prix du courtier, pendant que le trader prepare
    son ordre. N'envoie rien."""
    now, request = datetime.now(UTC), body.to_request()
    verdict = check_request(session, redis, user_id_of(user), request, now)
    evaluated = _evaluation(session, request, verdict, now)
    return evaluated.__dict__ | check_json(verdict.result, verdict.entry_price, verdict.price_ts)

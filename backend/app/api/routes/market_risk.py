"""Synthese de risque par symbole et alertes en cours."""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel

from app.api.deps import CurrentUser, SessionDep
from app.core.config import get_settings
from app.models.base import as_utc
from app.risk.alerts import AlertLevel, RiskSummary, no_data_alert, summarize
from app.services.market import CANDLE_DURATIONS, Symbol, Timeframe, active_symbols, read_candles

router = APIRouter(tags=["risk"])


class AlertOut(BaseModel):
    symbol: str
    level: AlertLevel
    code: str
    message: str
    value: float
    threshold: float


class RiskSummaryOut(BaseModel):
    symbol: str
    timeframe: str
    as_of: datetime
    last_price: float
    volatility: float | None
    max_drawdown: float
    current_drawdown: float
    sample_size: int
    alerts: list[AlertOut]


def _summary(session: SessionDep, symbol: str, timeframe: str, window: int) -> RiskSummary | None:
    candles = read_candles(session, symbol, timeframe, window)
    if not candles:
        return None
    return summarize(
        symbol,
        timeframe,
        [c.close for c in candles],
        as_utc(candles[-1].ts),
        CANDLE_DURATIONS[timeframe],
        datetime.now(UTC),
    )


@router.get("/risk/summary", response_model=RiskSummaryOut)
def risk_summary(
    _: CurrentUser,
    session: SessionDep,
    symbol: Symbol,
    timeframe: Timeframe = "1h",
    window: int = Query(720, ge=10, le=5000, description="Bougies prises en compte"),
) -> RiskSummary:
    summary = _summary(session, symbol, timeframe, window)
    if summary is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Aucune donnee pour {symbol} {timeframe}")
    return summary


@router.get("/alerts", response_model=list[AlertOut])
def alerts(
    _: CurrentUser,
    session: SessionDep,
    timeframe: Timeframe = "1h",
    window: int = Query(720, ge=10, le=5000),
) -> list[AlertOut]:
    """Alertes en cours sur les actifs suivis, critiques d'abord.

    Un actif suivi sans aucune bougie donne une alerte `no_data` : jamais un
    faux « rien a signaler ». 400 si l'unite de temps n'est pas collectee :
    tous les actifs seraient sinon en `no_data`.
    """
    collected = get_settings().market_timeframes
    if timeframe not in collected:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Unite de temps non collectee : {timeframe} (collectees : {', '.join(collected)})",
        )
    found: list[AlertOut] = []
    for symbol in active_symbols(session):
        summary = _summary(session, symbol, timeframe, window)
        raised = summary.alerts if summary else [no_data_alert(symbol, timeframe)]
        found.extend(AlertOut(**a.__dict__) for a in raised)
    order = {"critical": 0, "warning": 1, "stale": 2}
    return sorted(found, key=lambda a: order[a.level])

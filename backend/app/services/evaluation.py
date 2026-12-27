"""L'evaluation d'une position controlee par le gilet, avec les donnees de marche
(#336 ; docs/API.md, 5.8). Le calcul est dans app.risk.evaluation, en fonctions pures."""

from datetime import datetime, timedelta

from sqlmodel import Session

from app.models.base import as_utc
from app.risk.alerts import DEFAULT_THRESHOLDS, late_candles
from app.risk.evaluation import Evaluation, Market, average_true_range, evaluate
from app.risk.metrics import realized_volatility
from app.services.gilet import PositionRequest, Verdict
from app.services.market import CANDLE_DURATIONS, Timeframe, read_candles

TIMEFRAME: Timeframe = "1h"
# Comme le cone de volatilite (routes/analysis.py) : meme historique, meme minimum, et
# le meme ecart-type des rendements. Il est recalcule ici plutot que demande au service
# ML : ce controle tourne pendant que le trader regle sa position, et doit repondre
# meme si le ML est arrete.
HISTORY, MIN_CANDLES = 500, 31


def read_market(session: Session, symbol: str, now: datetime) -> Market | None:
    """L'agitation du marche, ou None si l'historique est trop court ou perime."""
    candles = read_candles(session, symbol, TIMEFRAME, HISTORY)
    if len(candles) < MIN_CANDLES:
        return None
    step = CANDLE_DURATIONS[TIMEFRAME]
    if late_candles(as_utc(candles[-1].ts), step, now) > DEFAULT_THRESHOLDS.stale_after_candles:
        return None
    atr = average_true_range([(c.high, c.low, c.close) for c in candles])
    volatility = realized_volatility([c.close for c in candles], timedelta(days=365) / step)
    if atr is None or volatility is None:
        return None
    return Market(atr=atr, volatility=volatility)


def evaluate_request(
    session: Session, request: PositionRequest, verdict: Verdict, now: datetime
) -> Evaluation:
    stop = request.stop_price
    return evaluate(
        verdict.result,
        None if stop is None else abs(verdict.price.price - stop),
        verdict.risk_limit_pct,
        verdict.daily_loss_limit_used,
        read_market(session, request.symbol, now),
    )

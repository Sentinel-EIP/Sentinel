"""Les alertes de comportement d'un trader : lecture de ses positions (#337).
Les regles sont dans app.risk.behavior, en fonctions pures."""

from datetime import datetime, timedelta

from sqlmodel import Session, col, select

from app.core.config import get_settings
from app.models import Position
from app.models.base import as_utc
from app.risk.behavior import (
    USUAL_SIZE_TRADE_COUNT,
    BehaviorAlert,
    BehaviorThresholds,
    LosingTrade,
    Trade,
    overtrading_alert,
    size_alerts,
)
from app.risk.limits import LimitKind, day_start
from app.services.portfolio import pnl_at
from app.services.risk_rules import rule_states

# Les alertes portent sur les positions prises depuis 7 jours.
PERIOD = timedelta(days=7)


def behavior_thresholds() -> BehaviorThresholds:
    settings = get_settings()
    return BehaviorThresholds(
        revenge_size_ratio=settings.REVENGE_SIZE_RATIO,
        revenge_window=timedelta(minutes=settings.REVENGE_WINDOW_MINUTES),
        oversized_size_ratio=settings.OVERSIZED_SIZE_RATIO,
    )


def _trades(session: Session, user_id: int, since: datetime) -> list[Trade]:
    """Les positions prises depuis `since` et les USUAL_SIZE_TRADE_COUNT d'avant, dans l'ordre."""
    newest_first = (col(Position.opened_at).desc(), col(Position.id).desc())
    query = select(Position).where(Position.user_id == user_id).order_by(*newest_first)
    recent = session.exec(query.where(col(Position.opened_at) >= since)).all()
    before = session.exec(
        query.where(col(Position.opened_at) < since).limit(USUAL_SIZE_TRADE_COUNT)
    ).all()
    return [
        Trade(p.id, as_utc(p.opened_at), p.quantity * p.entry_price)
        for p in reversed([*recent, *before])
        if p.id is not None
    ]


def _losses(session: Session, user_id: int, since: datetime) -> list[LosingTrade]:
    """Les positions fermees en perte depuis `since`, quelle que soit leur ouverture."""
    query = select(Position).where(
        Position.user_id == user_id, Position.status == "closed", col(Position.closed_at) >= since
    )
    return [
        LosingTrade(p.id, as_utc(p.closed_at))
        for p in session.exec(query)
        if p.id is not None
        and p.closed_at is not None
        and p.exit_price is not None
        and pnl_at(p, p.exit_price) < 0
    ]


def behavior_alerts(session: Session, user_id: int, now: datetime) -> list[BehaviorAlert]:
    """Les alertes du trader sur 7 jours, la plus recente d'abord."""
    thresholds, since = behavior_thresholds(), now - PERIOD
    trades = _trades(session, user_id, since)
    losses = _losses(session, user_id, since - thresholds.revenge_window)
    alerts = size_alerts(trades, losses, since, thresholds)
    trades_today = [t for t in trades if t.opened_at >= day_start(now)]
    daily_limit = rule_states(session, user_id, now)[LimitKind.DAILY_TRADES].current
    overtrading = overtrading_alert(trades_today, daily_limit)
    if overtrading:
        alerts.append(overtrading)
    return sorted(alerts, key=lambda a: (a.at, a.position_ids), reverse=True)

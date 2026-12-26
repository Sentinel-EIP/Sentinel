"""Analyse du comportement du trader par regles (#197, #337).

Fonctions pures, sans base ni reseau. Trois comportements, une alerte chacun :
- trading de revanche : une position bien plus grosse que d'habitude, prise juste
  apres une perte ;
- position trop grosse : la meme taille, sans perte juste avant ;
- surtrading : le trader atteint sa propre limite de trades du jour.

La taille d'une position est sa valeur a l'entree (quantite x prix) : une quantite
seule ne compare pas du BTC et du SOL.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from statistics import median

from app.risk.limits import EPSILON, Mode, Rule
from app.risk.messages import french_number

# Taille habituelle : mediane des derniers trades pris avant la position jugee.
USUAL_TRADES = 20
# En dessous, la mediane ne veut rien dire : aucune alerte de taille.
MIN_TRADES = 5


class BehaviorKind(StrEnum):
    OVERTRADING = "overtrading"
    REVENGE_TRADING = "revenge_trading"
    OVERSIZED_POSITION = "oversized_position"


class Severity(StrEnum):
    WARNING = "warning"
    CRITICAL = "critical"


@dataclass(frozen=True)
class Thresholds:
    """Reglables par variables d'environnement (app.core.config)."""

    revenge_size_ratio: float = 2.0
    revenge_window: timedelta = timedelta(minutes=15)
    oversized_size_ratio: float = 2.0


@dataclass(frozen=True)
class Trade:
    id: int
    opened_at: datetime
    size: float  # quantite x prix d'entree


@dataclass(frozen=True)
class Loss:
    """Une position fermee en perte."""

    position_id: int
    closed_at: datetime


@dataclass(frozen=True)
class Alert:
    kind: BehaviorKind
    severity: Severity
    at: datetime
    position_ids: tuple[int, ...]
    evidence: dict[str, float]
    message: str


def usual_size(previous: Sequence[Trade]) -> float | None:
    """La taille habituelle, ou None s'il y a trop peu de trades pour la connaitre."""
    if len(previous) < MIN_TRADES:
        return None
    return median(t.size for t in previous[-USUAL_TRADES:])


def _last_loss(trade: Trade, losses: Sequence[Loss], window: timedelta) -> Loss | None:
    """La perte la plus recente, si la position a ete prise dans le delai (compris)."""
    recent = [loss for loss in losses if timedelta(0) <= trade.opened_at - loss.closed_at <= window]
    return max(recent, key=lambda loss: (loss.closed_at, loss.position_id), default=None)


def _size_alert(
    trade: Trade, usual: float, losses: Sequence[Loss], limits: Thresholds
) -> Alert | None:
    ratio = trade.size / usual
    times = f"{french_number(ratio)} fois votre taille habituelle"
    loss = _last_loss(trade, losses, limits.revenge_window)
    if loss is not None and ratio >= limits.revenge_size_ratio - EPSILON:
        minutes = (trade.opened_at - loss.closed_at).total_seconds() / 60
        return Alert(
            BehaviorKind.REVENGE_TRADING,
            Severity.WARNING,
            trade.opened_at,
            (loss.position_id, trade.id),
            {"size_ratio": round(ratio, 2), "minutes_after_loss": round(minutes, 1)},
            f"Position de {times}, {_delay(minutes)} apres une perte.",
        )
    if ratio >= limits.oversized_size_ratio - EPSILON:
        return Alert(
            BehaviorKind.OVERSIZED_POSITION,
            Severity.WARNING,
            trade.opened_at,
            (trade.id,),
            {"size_ratio": round(ratio, 2)},
            f"Position de {times}.",
        )
    return None


def _delay(minutes: float) -> str:
    whole = int(minutes)
    if whole == 0:
        return "moins d'une minute"
    return f"{whole} minute{'s' if whole > 1 else ''}"


def size_alerts(
    trades: Sequence[Trade], losses: Sequence[Loss], since: datetime, limits: Thresholds
) -> list[Alert]:
    """Revanche et positions trop grosses, pour les trades pris depuis `since`.

    `trades` va du plus ancien au plus recent, et contient aussi les trades
    precedents, qui donnent la taille habituelle. La position jugee n'en fait pas
    partie : une grosse position ne releve pas sa propre reference."""
    found = []
    for i, trade in enumerate(trades):
        usual = usual_size(trades[:i]) if trade.opened_at >= since else None
        alert = _size_alert(trade, usual, losses, limits) if usual else None
        if alert:
            found.append(alert)
    return found


def overtrading_alert(today: Sequence[Trade], limit: Rule) -> Alert | None:
    """Le trader a atteint sa limite de trades du jour (8 sur 8). `today` : les trades
    pris aujourd'hui, du plus ancien au plus recent.

    Rouge si la limite est en mode bloquer, avertissement sinon : comme le gilet."""
    if not today or len(today) < limit.value:
        return None
    reached_by = today[int(limit.value) - 1]
    return Alert(
        BehaviorKind.OVERTRADING,
        Severity.CRITICAL if limit.mode is Mode.BLOCK else Severity.WARNING,
        reached_by.opened_at,
        tuple(t.id for t in today),
        {"trades": len(today), "limit": limit.value},
        f"{len(today)} trades aujourd'hui, votre limite est {french_number(limit.value)}.",
    )

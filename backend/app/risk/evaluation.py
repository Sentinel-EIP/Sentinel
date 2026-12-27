"""Evaluation d'une position avant de la prendre : score de risque, points positifs et
negatifs (#336, regles de Jules du 25/12 ; docs/API.md, 5.8).

Fonctions pures, sans base ni reseau. Le score aide a decider, il ne bloque rien : le
verdict reste celui du gilet (app.risk.check).
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import pairwise

from app.risk.alerts import DEFAULT_THRESHOLDS
from app.risk.check import CheckResult
from app.risk.limits import EPSILON
from app.risk.messages import french_number, french_number_distinct_from

MODEL_VERSION = "eval-0.1"
ATR_CANDLES = 14


@dataclass(frozen=True)
class Weights:
    """Points de risque de chaque critere, 100 au total."""

    risk: float = 40
    stop: float = 25
    reward: float = 20
    volatility: float = 15


@dataclass(frozen=True)
class Parameters:
    weights: Weights = field(default_factory=Weights)
    good_reward: float = 2.0  # gain/risque a partir duquel la position est interessante
    poor_reward: float = 1.0  # en dessous, elle risque plus qu'elle ne vise
    near_daily_loss: float = 0.8  # part de la limite de perte du jour deja consommee
    # Volatilite annualisee : memes seuils que les alertes de marche (/alerts).
    high_volatility: float = DEFAULT_THRESHOLDS.volatility_warning
    max_volatility: float = DEFAULT_THRESHOLDS.volatility_critical


@dataclass(frozen=True)
class Market:
    """Ce que le marche fait en ce moment."""

    atr: float  # amplitude moyenne d'une bougie, dans la devise de l'actif
    volatility: float  # annualisee (0.8 = 80 %)


@dataclass(frozen=True)
class Point:
    code: str
    message: str


@dataclass(frozen=True)
class Evaluation:
    risk_score: int | None  # 0 (faible) a 100 (fort) ; None sans donnees de marche
    reward_risk_ratio: float | None
    amount_at_risk: float
    pros: tuple[Point, ...]
    cons: tuple[Point, ...]
    # Aucune des deux n'est mesuree pour l'instant (Sentinel-Lab) : jamais inventees.
    confidence: float | None = None
    reliability: float | None = None
    model_version: str = MODEL_VERSION


def average_true_range(
    candles: Sequence[tuple[float, float, float]], period: int = ATR_CANDLES
) -> float | None:
    """ATR : moyenne des `period` dernieres amplitudes. Chaque bougie = (haut, bas,
    cloture). L'amplitude compte aussi l'ecart avec la cloture precedente."""
    if len(candles) < period + 1:
        return None
    recent = candles[-period - 1 :]
    ranges = [
        max(high, previous) - min(low, previous)
        for (_, _, previous), (high, low, _) in pairwise(recent)
    ]
    return sum(ranges) / period


def _risk(check: CheckResult, limit_pct: float) -> tuple[float, Point]:
    risk, limit = french_number_distinct_from(check.risk_pct, limit_pct), french_number(limit_pct)
    text = f"Risque de {risk} % du capital, pour une limite de {limit} %"
    over = check.risk_pct > limit_pct + EPSILON
    code = "risk_above_limit" if over else "risk_within_limit"
    return min(1.0, check.risk_pct / limit_pct), Point(code, text)


def _stop(check: CheckResult, stop_distance: float | None, market: Market | None) -> list[Point]:
    if check.stop_issue is not None or stop_distance is None:
        return [Point("no_stop", "Aucun stop valable : toute la position est en jeu")]
    points = [Point("has_stop", "Un stop limite la perte")]
    if market is None:
        return points
    if stop_distance < market.atr - EPSILON:
        text = "Stop a moins d'une amplitude moyenne du prix : le bruit peut le toucher"
        return [*points, Point("stop_inside_noise", text)]
    return [*points, Point("stop_outside_noise", "Stop hors du bruit habituel du marche")]


def _missing_reward(ratio: float | None, parameters: Parameters) -> tuple[float, Point | None]:
    """Sans objectif ou sans stop valable, le rapport est inconnu : le risque compte en
    entier, mais aucun point n'est affiche."""
    if ratio is None:
        return 1.0, None
    text = f"Gain vise de {french_number(ratio)} fois le risque"
    span = parameters.good_reward - parameters.poor_reward
    missing = min(1.0, max(0.0, (parameters.good_reward - ratio) / span))
    if ratio >= parameters.good_reward - EPSILON:
        return missing, Point("good_reward_risk", text)
    if ratio < parameters.poor_reward - EPSILON:
        return missing, Point("poor_reward_risk", text)
    return missing, None


_PROS = {"risk_within_limit", "has_stop", "good_reward_risk", "stop_outside_noise"}


def evaluate(
    check: CheckResult,
    stop_distance: float | None,
    risk_limit_pct: float,
    daily_loss_limit_used: float,
    market: Market | None,
    parameters: Parameters | None = None,
) -> Evaluation:
    """L'evaluation d'une position deja controlee par le gilet.

    `stop_distance` : ecart entre le prix et le stop. `daily_loss_limit_used` : part de la
    limite de perte du jour deja consommee (1 = atteinte). `market` : None si les
    donnees manquent ou sont perimees, et il n'y a alors pas de score."""
    parameters = parameters or Parameters()
    weights = parameters.weights
    risk, risk_point = _risk(check, risk_limit_pct)
    stop_points = _stop(check, stop_distance, market)
    missing_reward, reward_point = _missing_reward(check.reward_risk_ratio, parameters)
    points = [risk_point, *stop_points, *([reward_point] if reward_point else [])]
    if daily_loss_limit_used >= parameters.near_daily_loss - EPSILON:
        text = "Votre perte du jour est proche de votre limite, ou l'a atteinte"
        points.append(Point("near_daily_loss_limit", text))
    score = None
    if market is not None:
        if market.volatility >= parameters.high_volatility:
            yearly = french_number(round(market.volatility * 100))
            text = f"Marche tres agite : volatilite de {yearly} % par an"
            points.append(Point("high_volatility", text))
        bad_stop = any(p.code in ("no_stop", "stop_inside_noise") for p in stop_points)
        score = round(
            weights.risk * risk
            + weights.stop * bad_stop
            + weights.reward * missing_reward
            + weights.volatility * min(1.0, market.volatility / parameters.max_volatility)
        )
    return Evaluation(
        risk_score=score,
        reward_risk_ratio=check.reward_risk_ratio,
        amount_at_risk=check.amount_at_risk,
        pros=tuple(p for p in points if p.code in _PROS),
        cons=tuple(p for p in points if p.code not in _PROS),
    )

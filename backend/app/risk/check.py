"""Gilet pare-balles : le controle d'une position avant qu'elle soit prise.

Fonctions pures, sans base ni reseau (contrat front-back, docs/API.md, 5.2 et 5.3).
Une sortie n'est jamais bloquee. Le stop d'une position deja ouverte : app.risk.stop_change.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

from app.risk.limits import EPSILON, PERIOD_KINDS, LimitKind, Mode, Rule, period_end
from app.risk.messages import (
    NO_STOP,
    OLD_CAPITAL_MESSAGE,
    REACHED_AGAIN_MESSAGES,
    USELESS_STOP,
    limit_message,
)


class Side(StrEnum):
    LONG = "long"
    SHORT = "short"


class StopIssue(StrEnum):
    MISSING = "missing"
    WRONG_SIDE = "wrong_side"


class Decision(StrEnum):
    OK = "ok"
    WARN = "warn"
    BLOCK = "block"


@dataclass(frozen=True)
class PositionPlan:
    side: Side
    quantity: float
    entry_price: float
    stop_price: float | None = None
    target_price: float | None = None


@dataclass(frozen=True)
class PositionRisk:
    amount: float
    stop_issue: StopIssue | None


def position_risk(plan: PositionPlan) -> PositionRisk:
    """Ce que la position peut perdre : |entree - stop| x quantite.

    Sans stop, ou avec un stop egal a l'entree ou du mauvais cote, le stop ne
    limite aucune perte : toute la position est a risque (quantite x entree).
    """
    whole = plan.quantity * plan.entry_price
    if plan.stop_price is None:
        return PositionRisk(whole, StopIssue.MISSING)
    gap = loss_per_unit(plan.side, plan.entry_price, plan.stop_price)
    if gap <= 0:
        return PositionRisk(whole, StopIssue.WRONG_SIDE)
    return PositionRisk(gap * plan.quantity, None)


def loss_per_unit(side: Side, price: float, level: float) -> float:
    """Ecart entre un prix et un niveau, positif quand ce niveau est du cote des pertes : sous
    le prix a l'achat, au-dessus a la vente. C'est la qu'un stop doit etre."""
    return price - level if side is Side.LONG else level - price


def reward_risk_ratio(plan: PositionPlan) -> float | None:
    """Gain vise / perte acceptee. None sans objectif, sans stop valable, ou si
    l'objectif est du mauvais cote (il ne rapporterait rien)."""
    if plan.target_price is None or plan.stop_price is None:
        return None
    risk = loss_per_unit(plan.side, plan.entry_price, plan.stop_price)
    reward = -loss_per_unit(plan.side, plan.entry_price, plan.target_price)
    if risk <= 0 or reward <= 0:
        return None
    return reward / risk


@dataclass(frozen=True)
class PeriodState:
    """La journee du trader a Paris, et sa semaine : trades pris et resultats."""

    day_trade_count: int
    day_realized_pnl: float
    # Somme des positions ouvertes en perte seulement (portfolio.unrealized_losses).
    unrealized_losses: float
    # La limite de perte a deja bloque le trader aujourd'hui : elle reste atteinte
    # jusqu'a minuit, meme si le prix remonte.
    day_loss_already_blocked: bool = False
    # La semaine, depuis lundi : resultat des positions fermees (aujourd'hui compris), et
    # limite deja touchee, comme ci-dessus.
    week_realized_pnl: float = 0.0
    week_loss_already_blocked: bool = False
    # Le capital qui sert a la semaine : une hausse n'y compte qu'a partir du lundi suivant.
    # None : le capital en vigueur.
    week_capital: float | None = None

    def already_blocked(self, kind: LimitKind) -> bool:
        if kind is LimitKind.WEEKLY_LOSS:
            return self.week_loss_already_blocked
        return kind is LimitKind.DAILY_LOSS and self.day_loss_already_blocked


def _loss_pct(realized: float, unrealized: float, capital: float) -> float:
    """Perte en % du capital declare : resultat des positions fermees + perte latente des
    positions ouvertes (decide le 20/12). Une periode en gain vaut 0.

    Un gain latent ne compte pas : il peut disparaitre, et effacerait une perte deja
    prise juste assez longtemps pour ouvrir une position de plus."""
    loss = -(realized + min(unrealized, 0.0))
    return max(0.0, loss) / capital * 100  # 0.0 en premier : jamais « -0.0 »


def day_loss_pct(periods: PeriodState, capital: float) -> float:
    return _loss_pct(periods.day_realized_pnl, periods.unrealized_losses, capital)


def week_loss_pct(periods: PeriodState, capital: float) -> float:
    return _loss_pct(
        periods.week_realized_pnl, periods.unrealized_losses, periods.week_capital or capital
    )


def _period_value(kind: LimitKind, periods: PeriodState, capital: float) -> float:
    """Ce que le trader a deja consomme d'une limite du jour ou de la semaine."""
    if kind is LimitKind.DAILY_TRADES:
        return periods.day_trade_count
    if kind is LimitKind.DAILY_LOSS:
        return day_loss_pct(periods, capital)
    if kind is LimitKind.WEEKLY_LOSS:
        return week_loss_pct(periods, capital)
    raise ValueError(f"{kind} n'est pas une limite du jour ou de la semaine")


def limit_reached(kind: LimitKind, rule: Rule, periods: PeriodState, capital: float) -> bool:
    """Une limite du jour ou de la semaine est atteinte des que le compteur egale le seuil
    (8 sur 8), et le reste jusqu'au bout si elle a deja bloque."""
    value = _period_value(kind, periods, capital)
    return periods.already_blocked(kind) or value >= rule.value - EPSILON


def daily_loss_limit_used(rule: Rule, periods: PeriodState, capital: float) -> float:
    """Part de la limite de perte du jour deja consommee : 1 des qu'elle est atteinte."""
    if limit_reached(LimitKind.DAILY_LOSS, rule, periods, capital):
        return 1.0
    return day_loss_pct(periods, capital) / rule.value


def blocked_until(
    kind: LimitKind, rule: Rule, periods: PeriodState, capital: float, now: datetime
) -> datetime | None:
    """Fin du blocage d'une limite du jour ou de la semaine atteinte en mode bloquer."""
    if limit_reached(kind, rule, periods, capital) and rule.mode is Mode.BLOCK:
        return period_end(kind, now)
    return None


@dataclass(frozen=True)
class Violation:
    kind: LimitKind
    mode: Mode
    limit: float
    value: float
    message: str
    # Fin du blocage : pour une limite du jour ou de la semaine en mode bloquer.
    # None en mode avertir, et pour une limite sur la position elle-meme : aucune heure ne
    # la leve, il faut reduire la position, en fermer une autre ou mettre un stop.
    unblocks_at: datetime | None = None


@dataclass(frozen=True)
class CheckResult:
    decision: Decision
    amount_at_risk: float
    risk_pct: float
    reward_risk_ratio: float | None
    stop_issue: StopIssue | None
    violations: tuple[Violation, ...]


def check_new_position(
    plan: PositionPlan,
    rules: Mapping[LimitKind, Rule],
    periods: PeriodState,
    capital: float,
    now: datetime,
    open_positions_value: float = 0.0,
) -> CheckResult:
    """Le verdict du gilet sur une position a ouvrir. `open_positions_value` : valeur au prix du
    moment des positions deja ouvertes, 0 s'il n'y en a pas.

    block si au moins une limite depassee est en mode bloquer, warn si toutes
    celles depassees sont en mode avertir, ok sinon.
    """
    if capital <= 0:
        raise ValueError("le capital doit etre positif")
    risk = position_risk(plan)
    risk_pct = risk.amount / capital * 100
    exposure_pct = (open_positions_value + plan.quantity * plan.entry_price) / capital * 100
    values = {LimitKind.RISK_PER_TRADE: risk_pct, LimitKind.TOTAL_EXPOSURE: exposure_pct}
    violations = (
        *stop_violations(risk.stop_issue, rules[LimitKind.REQUIRE_STOP]),
        *position_violations(values, rules),
        *period_violations(rules, periods, capital, now),
    )
    return CheckResult(
        decision=decide(violations),
        amount_at_risk=risk.amount,
        risk_pct=risk_pct,
        reward_risk_ratio=reward_risk_ratio(plan),
        stop_issue=risk.stop_issue,
        violations=violations,
    )


def stop_violations(issue: StopIssue | None, rule: Rule) -> list[Violation]:
    """Le trader s'est oblige a mettre un stop : un stop du mauvais cote n'en est pas un."""
    if not rule.value or issue is None:
        return []
    message = NO_STOP if issue is StopIssue.MISSING else USELESS_STOP
    return [Violation(LimitKind.REQUIRE_STOP, rule.mode, rule.value, 0, message)]


def position_violations(
    values: Mapping[LimitKind, float], rules: Mapping[LimitKind, Rule]
) -> list[Violation]:
    """Les limites que cette position ferait depasser : la reduire suffit.

    Le risque ne voit que l'ecart au stop : un stop colle au prix laissait passer une
    position de mille fois le capital. L'exposition regarde la valeur entiere."""
    return [
        _violation(kind, rules[kind], value)
        for kind, value in values.items()
        if value > rules[kind].value + EPSILON
    ]


def period_violations(
    rules: Mapping[LimitKind, Rule],
    periods: PeriodState,
    capital: float,
    now: datetime,
    kinds: Iterable[LimitKind] = PERIOD_KINDS,
) -> list[Violation]:
    """Les limites du jour et de la semaine deja atteintes, parmi `kinds`."""
    # La perte latente seule : la ou elle atteint la limite, attendre ne change rien.
    unrealized_loss_pct = _loss_pct(0.0, periods.unrealized_losses, capital)
    found = []
    for kind in kinds:
        rule = rules[kind]
        if limit_reached(kind, rule, periods, capital):
            until = blocked_until(kind, rule, periods, capital, now)
            violation = _violation(kind, rule, _period_value(kind, periods, capital), until)
            notes = [violation.message]
            if kind in REACHED_AGAIN_MESSAGES and unrealized_loss_pct >= rule.value - EPSILON:
                notes.append(REACHED_AGAIN_MESSAGES[kind])
            if kind is LimitKind.WEEKLY_LOSS and (periods.week_capital or capital) < capital:
                notes.append(OLD_CAPITAL_MESSAGE)
            found.append(replace(violation, message=" ".join(notes)))
    return found


def decide(violations: tuple[Violation, ...]) -> Decision:
    if any(v.mode is Mode.BLOCK for v in violations):
        return Decision.BLOCK
    return Decision.WARN if violations else Decision.OK


def _violation(
    kind: LimitKind, rule: Rule, value: float, unblocks_at: datetime | None = None
) -> Violation:
    message = limit_message(kind, value, rule.value)
    return Violation(kind, rule.mode, rule.value, value, message, unblocks_at)

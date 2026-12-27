"""Gilet pare-balles : changer le stop d'une position deja ouverte (docs/API.md, 5.4).

Fonctions pures, sans base ni reseau. Resserrer un stop protege mieux : le gilet ne s'y
oppose jamais, meme pendant un blocage. L'eloigner ou le retirer laisse la position perdre
davantage : les limites du trader s'appliquent."""

from collections.abc import Mapping
from datetime import datetime

from app.risk.check import (
    CheckResult,
    PeriodState,
    PositionPlan,
    PositionRisk,
    StopIssue,
    decide,
    loss_per_unit,
    period_violations,
    position_risk,
    position_violations,
    reward_risk_ratio,
    stop_violations,
)
from app.risk.exit import active_stop
from app.risk.limits import LimitKind, Rule

# Pas de nouveau trade ici : ni le nombre de trades du jour, ni l'exposition ne changent.
LOSS_KINDS = (LimitKind.DAILY_LOSS, LimitKind.WEEKLY_LOSS)


def allows_bigger_loss(position: PositionPlan, stop_moved: bool, new_stop: float | None) -> bool:
    """Avec ce nouveau stop, la position peut-elle perdre plus qu'avec l'ancien ?

    Sans stop, ou avec un stop ignore (app.risk.exit), toute la position est deja en jeu :
    rien ne peut etre pire."""
    current_stop = active_stop(position, stop_moved)
    if current_stop is None:
        return False
    return new_stop is None or loss_per_unit(position.side, current_stop, new_stop) > 0


def check_new_stop(
    position_with_new_stop: PositionPlan,
    rules: Mapping[LimitKind, Rule],
    periods: PeriodState,
    capital: float,
    now: datetime,
) -> CheckResult:
    """Le verdict du gilet sur un stop eloigne ou retire. L'appelant a verifie que ce nouveau
    stop n'est pas deja atteint au prix du moment."""
    risk = position_risk(position_with_new_stop)
    if risk.stop_issue is StopIssue.WRONG_SIDE:
        # Au-dela du prix d'entree, il protege encore un gain : la position ne peut rien perdre.
        risk = PositionRisk(0.0, None)
    risk_pct = risk.amount / capital * 100
    violations = (
        *stop_violations(risk.stop_issue, rules[LimitKind.REQUIRE_STOP]),
        *position_violations({LimitKind.RISK_PER_TRADE: risk_pct}, rules),
        *period_violations(rules, periods, capital, now, LOSS_KINDS),
    )
    return CheckResult(
        decision=decide(violations),
        amount_at_risk=risk.amount,
        risk_pct=risk_pct,
        reward_risk_ratio=reward_risk_ratio(position_with_new_stop),
        stop_issue=risk.stop_issue,
        violations=violations,
    )

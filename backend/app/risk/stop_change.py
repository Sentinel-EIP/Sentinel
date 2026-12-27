"""Gilet pare-balles : changer le stop d'une position deja ouverte (docs/API.md, 5.4).

Fonctions pures, sans base ni reseau. Resserrer un stop protege mieux : le gilet ne s'y
oppose jamais, meme pendant un blocage. L'eloigner ou le retirer laisse la position perdre
davantage : les limites du trader s'appliquent."""

from collections.abc import Mapping
from datetime import datetime

from app.risk.check import (
    CheckResult,
    DayState,
    Order,
    PositionRisk,
    StopIssue,
    decide,
    period_violations,
    position_risk,
    position_violations,
    reward_risk_ratio,
    signed_gap,
    stop_violations,
)
from app.risk.exit import active_stop
from app.risk.limits import LimitKind, Rule

# Pas de nouveau trade ici : ni le nombre de trades du jour, ni l'exposition ne changent.
LOSS_KINDS = (LimitKind.DAILY_LOSS, LimitKind.WEEKLY_LOSS)


def loosens(position: Order, stop_moved: bool, new_stop: float | None) -> bool:
    """Avec ce nouveau stop, la position peut-elle perdre plus qu'avec l'ancien ?

    Sans stop, ou avec un stop ignore (app.risk.exit), toute la position est deja en jeu :
    rien ne peut etre pire."""
    current = active_stop(position, stop_moved)
    if current is None:
        return False
    return new_stop is None or signed_gap(position.side, current, new_stop) > 0


def check_new_stop(
    position: Order,
    rules: Mapping[LimitKind, Rule],
    day: DayState,
    capital: float,
    now: datetime,
) -> CheckResult:
    """Le verdict du gilet sur un stop eloigne ou retire. `position` porte deja le nouveau
    stop, dont l'appelant a verifie qu'il n'est pas atteint au prix du moment."""
    risk = position_risk(position)
    if risk.stop_issue is StopIssue.WRONG_SIDE:
        # Au-dela du prix d'entree, il protege encore un gain : la position ne peut rien perdre.
        risk = PositionRisk(0.0, None)
    risk_pct = risk.amount / capital * 100
    violations = (
        *stop_violations(risk.stop_issue, rules[LimitKind.REQUIRE_STOP]),
        *position_violations({LimitKind.RISK_PER_TRADE: risk_pct}, rules),
        *period_violations(rules, day, capital, now, LOSS_KINDS),
    )
    return CheckResult(
        decision=decide(violations),
        amount_at_risk=risk.amount,
        risk_pct=risk_pct,
        reward_risk_ratio=reward_risk_ratio(position),
        stop_issue=risk.stop_issue,
        violations=violations,
    )

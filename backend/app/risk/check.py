"""Gilet pare-balles : le controle d'une position avant qu'elle soit prise.

Fonctions pures, sans base ni reseau (contrat front-back, docs/API.md, 5.2 et 5.3).
Le controle ne regarde que l'ouverture : une sortie n'est jamais bloquee.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

from app.risk.limits import DAILY_KINDS, EPSILON, LimitKind, Mode, Rule, next_midnight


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
class Order:
    side: Side
    quantity: float
    entry_price: float
    stop_price: float | None = None
    target_price: float | None = None


@dataclass(frozen=True)
class PositionRisk:
    amount: float
    stop_issue: StopIssue | None


def position_risk(order: Order) -> PositionRisk:
    """Ce que la position peut perdre : |entree - stop| x quantite.

    Sans stop, ou avec un stop egal a l'entree ou du mauvais cote, le stop ne
    limite aucune perte : toute la position est a risque (quantite x entree).
    """
    whole = order.quantity * order.entry_price
    if order.stop_price is None:
        return PositionRisk(whole, StopIssue.MISSING)
    gap = _signed_gap(order.side, order.entry_price, order.stop_price)
    if gap <= 0:
        return PositionRisk(whole, StopIssue.WRONG_SIDE)
    return PositionRisk(gap * order.quantity, None)


def _signed_gap(side: Side, entry: float, stop: float) -> float:
    # Positif quand le stop est du bon cote : sous l'entree a l'achat, au-dessus a la vente.
    return entry - stop if side is Side.LONG else stop - entry


def reward_risk_ratio(order: Order) -> float | None:
    """Gain vise / perte acceptee. None sans objectif, sans stop valable, ou si
    l'objectif est du mauvais cote (il ne rapporterait rien)."""
    if order.target_price is None or order.stop_price is None:
        return None
    risk = _signed_gap(order.side, order.entry_price, order.stop_price)
    reward = -_signed_gap(order.side, order.entry_price, order.target_price)
    if risk <= 0 or reward <= 0:
        return None
    return reward / risk


@dataclass(frozen=True)
class DayState:
    """La journee du trader a Paris : trades pris et resultat du jour."""

    trades: int
    realized_pnl: float
    # Somme des positions ouvertes en perte seulement (portfolio.unrealized_losses).
    unrealized_pnl: float
    # La limite de perte a deja bloque le trader aujourd'hui : elle reste atteinte
    # jusqu'a minuit, meme si le prix remonte.
    loss_already_blocked: bool = False


def day_loss_pct(day: DayState, capital: float) -> float:
    """Perte du jour en % du capital declare : realise du jour + perte latente des
    positions ouvertes (decide le 20/12). Un jour en gain vaut 0.

    Un gain latent ne compte pas : il peut disparaitre, et effacerait une perte deja
    prise juste assez longtemps pour ouvrir une position de plus."""
    loss = -(day.realized_pnl + min(day.unrealized_pnl, 0.0))
    return max(0.0, loss) / capital * 100  # 0.0 en premier : jamais « -0.0 »


def daily_limit_reached(kind: LimitKind, rule: Rule, day: DayState, capital: float) -> bool:
    """Une limite du jour est atteinte des que le compteur egale le seuil (8 sur 8)."""
    if kind is LimitKind.DAILY_TRADES:
        return day.trades >= rule.value
    if kind is LimitKind.DAILY_LOSS:
        return day.loss_already_blocked or day_loss_pct(day, capital) >= rule.value - EPSILON
    raise ValueError(f"{kind} n'est pas une limite du jour")


def daily_loss_share(rule: Rule, day: DayState, capital: float) -> float:
    """Part de la limite de perte du jour deja consommee : 1 des qu'elle est atteinte."""
    if daily_limit_reached(LimitKind.DAILY_LOSS, rule, day, capital):
        return 1.0
    return day_loss_pct(day, capital) / rule.value


def blocked_until(
    kind: LimitKind, rule: Rule, day: DayState, capital: float, now: datetime
) -> datetime | None:
    """Fin du blocage d'une limite du jour atteinte en mode bloquer : le minuit suivant."""
    if daily_limit_reached(kind, rule, day, capital) and rule.mode is Mode.BLOCK:
        return next_midnight(now)
    return None


@dataclass(frozen=True)
class Violation:
    kind: LimitKind
    mode: Mode
    limit: float
    value: float
    message: str
    # Fin du blocage : le minuit suivant pour une limite du jour en mode bloquer.
    # None en mode avertir, et pour le risque par trade ou l'exposition totale : aucune
    # heure ne les leve, il faut reduire la position ou en fermer une autre.
    unblocks_at: datetime | None = None


@dataclass(frozen=True)
class CheckResult:
    decision: Decision
    amount_at_risk: float
    risk_pct: float
    reward_risk_ratio: float | None
    stop_issue: StopIssue | None
    violations: tuple[Violation, ...]


def check_order(
    order: Order,
    rules: Mapping[LimitKind, Rule],
    day: DayState,
    capital: float,
    now: datetime,
    open_value: float = 0.0,
) -> CheckResult:
    """Le verdict du gilet sur une position a ouvrir. `open_value` : valeur au prix du
    moment des positions deja ouvertes, 0 s'il n'y en a pas.

    block si au moins une limite depassee est en mode bloquer, warn si toutes
    celles depassees sont en mode avertir, ok sinon.
    """
    if capital <= 0:
        raise ValueError("le capital doit etre positif")
    risk = position_risk(order)
    risk_pct = risk.amount / capital * 100
    exposure_pct = (open_value + order.quantity * order.entry_price) / capital * 100
    violations = (
        *_position_violations(risk_pct, exposure_pct, rules),
        *_daily_violations(rules, day, capital, now),
    )
    return CheckResult(
        decision=_decision(violations),
        amount_at_risk=risk.amount,
        risk_pct=risk_pct,
        reward_risk_ratio=reward_risk_ratio(order),
        stop_issue=risk.stop_issue,
        violations=violations,
    )


def _position_violations(
    risk_pct: float, exposure_pct: float, rules: Mapping[LimitKind, Rule]
) -> list[Violation]:
    """Les limites que cette position ferait depasser : la reduire suffit.

    Le risque ne voit que l'ecart au stop : un stop colle au prix laissait passer une
    position de mille fois le capital. L'exposition regarde la valeur entiere."""
    values = {LimitKind.RISK_PER_TRADE: risk_pct, LimitKind.TOTAL_EXPOSURE: exposure_pct}
    return [
        _violation(kind, rules[kind], value)
        for kind, value in values.items()
        if value > rules[kind].value + EPSILON
    ]


def _daily_violations(
    rules: Mapping[LimitKind, Rule], day: DayState, capital: float, now: datetime
) -> list[Violation]:
    found = []
    for kind in DAILY_KINDS:
        rule = rules[kind]
        if daily_limit_reached(kind, rule, day, capital):
            value = day.trades if kind is LimitKind.DAILY_TRADES else day_loss_pct(day, capital)
            until = blocked_until(kind, rule, day, capital, now)
            violation = _violation(kind, rule, value, until)
            if kind is LimitKind.DAILY_LOSS and _comes_back_tomorrow(rule, day, capital):
                violation = replace(violation, message=f"{violation.message} {_COMES_BACK}")
            found.append(violation)
    return found


def _comes_back_tomorrow(rule: Rule, day: DayState, capital: float) -> bool:
    """La perte latente atteint la limite a elle seule : sans fermer, minuit ne change rien."""
    latent = DayState(trades=0, realized_pnl=0.0, unrealized_pnl=day.unrealized_pnl)
    return day_loss_pct(latent, capital) >= rule.value - EPSILON


def _decision(violations: tuple[Violation, ...]) -> Decision:
    if any(v.mode is Mode.BLOCK for v in violations):
        return Decision.BLOCK
    return Decision.WARN if violations else Decision.OK


def french_number(number: float, decimals: int = 2) -> str:
    # 1.6 -> "1,6" ; 1.0 -> "1" : l'ecriture francaise des messages. Pas de format « g » :
    # il ecrirait 912345000 en « 9,12345e+08 ».
    return f"{number:.{decimals}f}".rstrip("0").rstrip(".").replace(".", ",")


_MESSAGES = {
    LimitKind.RISK_PER_TRADE: "Cette position risque {value} % de votre capital, "
    "votre limite est {limit} %.",
    LimitKind.TOTAL_EXPOSURE: "Avec cette position, vos positions ouvertes valent {value} % de "
    "votre capital, votre limite est {limit} %.",
    LimitKind.DAILY_TRADES: "Vous avez pris {value} trades aujourd'hui, votre limite est {limit}.",
    LimitKind.DAILY_LOSS: "Votre perte du jour atteint {value} % de votre capital, "
    "votre limite est {limit} %.",
}

# La perte est repassee sous la limite apres l'avoir touchee : le dire, sinon le
# message semble faux.
_LOSS_ALREADY_BLOCKED = (
    "Votre perte du jour a touche votre limite de {limit} %. Elle est maintenant de "
    "{value} %, mais le blocage tient jusqu'a minuit."
)


_COMES_BACK = "Vos positions ouvertes suffisent a l'atteindre : demain aussi, si vous les gardez."


def apart(value: float, limit: float) -> str:
    """La valeur, avec assez de decimales pour ne pas s'ecrire comme la limite quand elle
    en differe : jamais « risque 1 %, votre limite est 1 % »."""
    for decimals in range(2, 7):
        text = french_number(value, decimals)
        if text != french_number(limit, decimals):
            break
    return text


def _violation(
    kind: LimitKind, rule: Rule, value: float, unblocks_at: datetime | None = None
) -> Violation:
    template = _MESSAGES[kind]
    if kind is LimitKind.DAILY_LOSS and value < rule.value - EPSILON:
        template = _LOSS_ALREADY_BLOCKED
    message = template.format(value=apart(value, rule.value), limit=french_number(rule.value))
    return Violation(kind, rule.mode, rule.value, value, message, unblocks_at)

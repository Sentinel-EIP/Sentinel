"""Gilet pare-balles : les limites du trader, la journee et les changements de regle.

Fonctions pures, sans base ni reseau. Les regles viennent du contrat front-back
(docs/API.md, partie 5), elles-memes reprises de la maquette du MVP :
- des limites, chacune avec une valeur et un mode (avertir ou bloquer) ;
- la journee va de minuit a minuit, heure de Paris, et la semaine du lundi au dimanche ;
- durcir une limite s'applique tout de suite, l'assouplir au minuit suivant (au lundi
  suivant pour la perte de la semaine).
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

PARIS = ZoneInfo("Europe/Paris")

# Marge des comparaisons de nombres a virgule (0.1 + 0.2 != 0.3).
EPSILON = 1e-9


class Mode(StrEnum):
    WARN = "warn"
    BLOCK = "block"


class LimitKind(StrEnum):
    RISK_PER_TRADE = "max_risk_per_trade_pct"
    DAILY_TRADES = "max_daily_trades"
    DAILY_LOSS = "max_daily_loss_pct"
    WEEKLY_LOSS = "max_weekly_loss_pct"
    TOTAL_EXPOSURE = "max_total_exposure_pct"
    REQUIRE_STOP = "require_stop"  # valeur 1 : active, 0 : inactive


# Limites du jour ou de la semaine : atteintes en mode bloquer, elles bloquent jusqu'a la
# fin de la periode. Les autres jugent chaque position.
PERIOD_KINDS = (LimitKind.DAILY_TRADES, LimitKind.DAILY_LOSS, LimitKind.WEEKLY_LOSS)


@dataclass(frozen=True)
class Rule:
    value: float
    mode: Mode


@dataclass(frozen=True)
class Bounds:
    minimum: float
    maximum: float
    step: float

    def accepts(self, value: float) -> bool:
        if not self.minimum - EPSILON <= value <= self.maximum + EPSILON:
            return False
        steps = (value - self.minimum) / self.step
        return abs(steps - round(steps)) < EPSILON

    def snap(self, value: float) -> float:
        """La valeur exacte du pas : 1.0000000005 trade serait compte comme 2."""
        return self.minimum + round((value - self.minimum) / self.step) * self.step


# Valeurs, modes et bornes de la maquette (contrat, partie 5.2), sauf la perte de la
# semaine, l'exposition totale et le stop obligatoire, absents de la maquette et ajoutes
# les 25 et 26/12.
DEFAULT_RULES = {
    LimitKind.RISK_PER_TRADE: Rule(1.0, Mode.WARN),
    LimitKind.DAILY_TRADES: Rule(8, Mode.BLOCK),
    LimitKind.DAILY_LOSS: Rule(3.0, Mode.BLOCK),
    LimitKind.WEEKLY_LOSS: Rule(6.0, Mode.BLOCK),
    LimitKind.TOTAL_EXPOSURE: Rule(100, Mode.BLOCK),
    LimitKind.REQUIRE_STOP: Rule(0, Mode.BLOCK),
}
BOUNDS = {
    LimitKind.RISK_PER_TRADE: Bounds(0.5, 5, 0.5),
    LimitKind.DAILY_TRADES: Bounds(1, 30, 1),
    LimitKind.DAILY_LOSS: Bounds(1, 10, 0.5),
    LimitKind.WEEKLY_LOSS: Bounds(1, 20, 0.5),
    LimitKind.TOTAL_EXPOSURE: Bounds(10, 200, 10),
    LimitKind.REQUIRE_STOP: Bounds(0, 1, 1),
}


def _require_aware(now: datetime) -> None:
    # Une heure sans fuseau ne dit pas quel jour on est a Paris.
    if now.tzinfo is None:
        raise ValueError("now doit porter un fuseau horaire")


def paris_date(now: datetime) -> date:
    """Le jour du gilet : la date a Paris."""
    _require_aware(now)
    return now.astimezone(PARIS).date()


def _midnight(day: date) -> datetime:
    """Le debut de ce jour a Paris, en UTC."""
    return datetime.combine(day, time(0), tzinfo=PARIS).astimezone(UTC)


def day_start(now: datetime) -> datetime:
    """Le debut du jour du gilet : minuit a Paris, au plus tard now. En UTC."""
    return _midnight(paris_date(now))


def week_start(now: datetime) -> datetime:
    """Le debut de la semaine du gilet : lundi a minuit, au plus tard now. En UTC."""
    today = paris_date(now)
    return _midnight(today - timedelta(days=today.weekday()))


def next_midnight(now: datetime) -> datetime:
    """Le prochain minuit a Paris, strictement apres now (jamais l'instant present).
    En UTC : l'API renvoie cette heure telle quelle (docs/API.md, conventions).

    zoneinfo gere les changements d'heure : minuit a Paris vaut 23:00 UTC l'hiver,
    22:00 UTC l'ete. Le changement d'heure a lieu la nuit (2 h ou 3 h), jamais a minuit.
    """
    return _midnight(paris_date(now) + timedelta(days=1))


def period_end(kind: LimitKind | None, now: datetime) -> datetime:
    """Quand cette limite repart de zero : lundi a minuit pour la perte de la semaine, minuit
    pour les autres. Toujours apres now, en UTC.

    C'est la fin de son blocage, et le moment ou un assouplissement s'applique : sinon on
    assouplirait la limite de la semaine le soir pour continuer a perdre le lendemain."""
    if kind is not LimitKind.WEEKLY_LOSS:
        return next_midnight(now)
    today = paris_date(now)
    return _midnight(today + timedelta(days=7 - today.weekday()))


@dataclass(frozen=True)
class PendingChange:
    """Un assouplissement enregistre, qui attend la fin de la periode (period_end)."""

    rule: Rule
    effective_at: datetime


@dataclass(frozen=True)
class RuleState:
    """La regle en vigueur et l'eventuel changement en attente."""

    current: Rule
    pending: PendingChange | None = None


def _stricter_mode(a: Mode, b: Mode) -> Mode:
    return Mode.BLOCK if Mode.BLOCK in (a, b) else Mode.WARN


def apply_due_change(state: RuleState, now: datetime) -> RuleState:
    """Applique le changement en attente si son heure est passee."""
    _require_aware(now)
    if state.pending is not None and now >= state.pending.effective_at:
        return RuleState(state.pending.rule)
    return state


def _hardened(current: Rule, requested: Rule, kind: LimitKind | None) -> Rule:
    """Ce qui, dans la demande, durcit la regle : applicable tout de suite.

    Une valeur plus basse est plus stricte, et bloquer est plus strict qu'avertir. Seule
    exception, le stop obligatoire : 0 l'eteint, et eteint son mode ne compte pas. Sinon
    l'allumer en mode avertir bloquerait jusqu'a minuit, a cause du mode d'une regle qui
    ne servait pas encore."""
    if kind is LimitKind.REQUIRE_STOP and not current.value:
        return requested
    if kind is LimitKind.REQUIRE_STOP and not requested.value:
        return current
    return Rule(min(requested.value, current.value), _stricter_mode(requested.mode, current.mode))


def request_change(
    state: RuleState, requested: Rule, now: datetime, kind: LimitKind | None = None
) -> RuleState:
    """Le trader demande une nouvelle regle : durcir tout de suite, assouplir au minuit
    suivant, ou au lundi suivant pour la perte de la semaine (period_end).

    Un changement qui fait les deux applique tout de suite ce qui durcit et met le
    reste en attente : de 3 % bloquer a 2 % avertir, la regle devient 2 % bloquer, et
    2 % avertir attend minuit.

    La demande remplace un changement deja en attente ; demander la regle qui
    s'appliquerait tout de suite annule l'attente.
    """
    immediate_rule = _hardened(apply_due_change(state, now).current, requested, kind)
    if immediate_rule == requested:
        return RuleState(immediate_rule)
    return RuleState(immediate_rule, PendingChange(requested, period_end(kind, now)))

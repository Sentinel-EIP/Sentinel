"""Sortie automatique : le prix a-t-il atteint le stop ou l'objectif d'une position ?

Fonctions pures, sans base ni reseau (contrat front-back, docs/API.md, 5.4)."""

from enum import StrEnum

from app.risk.check import PositionPlan, Side, loss_per_unit


class ExitReason(StrEnum):
    STOP_LOSS = "stop_loss"
    TAKE_PROFIT = "take_profit"


def level_reached(side: Side, reason: ExitReason, level: float, price: float) -> bool:
    """Ce niveau, stop ou objectif, ferme-t-il la position a ce prix ? L'egalite suffit."""
    gap = loss_per_unit(side, price, level)
    return gap <= 0 if reason is ExitReason.STOP_LOSS else gap >= 0


def active_stop(position: PositionPlan, moved: bool = False) -> float | None:
    """Le stop qui fermera vraiment la position, ou None.

    Fixe a l'ouverture du mauvais cote du prix d'entree, il est ignore : il serait
    « atteint » aussitot, et le controle du gilet l'a deja signale. Change depuis (`moved`),
    il a ete controle au prix du moment : il compte, meme au-dela de l'entree. C'est ainsi
    qu'un trader protege un gain."""
    stop = position.stop_price
    if stop is None or moved or loss_per_unit(position.side, position.entry_price, stop) > 0:
        return stop
    return None


def active_target(position: PositionPlan, moved: bool = False) -> float | None:
    """L'objectif qui fermera vraiment la position, ou None : meme regle que le stop."""
    target = position.target_price
    if target is None or moved or loss_per_unit(position.side, position.entry_price, target) < 0:
        return target
    return None


def exit_reason(
    position: PositionPlan, price: float, stop_moved: bool = False, target_moved: bool = False
) -> ExitReason | None:
    """Pourquoi fermer cette position a ce prix, ou None si elle reste ouverte.
    `stop_moved`, `target_moved` : ce niveau a ete change depuis l'ouverture."""
    levels = {
        ExitReason.STOP_LOSS: active_stop(position, stop_moved),
        ExitReason.TAKE_PROFIT: active_target(position, target_moved),
    }
    for reason, level in levels.items():
        if level is not None and level_reached(position.side, reason, level, price):
            return reason
    return None

"""Sortie automatique : le prix a-t-il atteint le stop ou l'objectif d'une position ?

Fonction pure, sans base ni reseau (contrat front-back, docs/API.md, 5.4)."""

from enum import StrEnum

from app.risk.check import Order, Side


class ExitReason(StrEnum):
    STOP_LOSS = "stop_loss"
    TAKE_PROFIT = "take_profit"


def exit_reason(position: Order, price: float) -> ExitReason | None:
    """Pourquoi fermer cette position a ce prix, ou None si elle reste ouverte.

    Un stop ou un objectif du mauvais cote du prix d'entree est ignore : il serait
    « atteint » des l'ouverture. Le controle du gilet a deja signale un tel stop."""
    way = 1 if position.side is Side.LONG else -1  # une vente gagne quand le prix baisse
    entry, stop, target = position.entry_price, position.stop_price, position.target_price
    if stop is not None and (entry - stop) * way > 0 and (price - stop) * way <= 0:
        return ExitReason.STOP_LOSS
    if target is not None and (target - entry) * way > 0 and (price - target) * way >= 0:
        return ExitReason.TAKE_PROFIT
    return None

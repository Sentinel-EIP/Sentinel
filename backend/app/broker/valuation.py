"""La valeur d'une position au prix du courtier, en devise du compte. Fonctions pures."""

from app.broker.messages import QuoteIn
from app.models import Mt5Position
from app.risk.check import Side


def closing_price(position: Mt5Position, quote: QuoteIn) -> float:
    """Le prix auquel la position se fermerait : un achat se revend au prix de vente (bid),
    une vente se rachete au prix d'achat (ask). L'ecart entre les deux est deja une perte."""
    return quote.bid if position.side == Side.LONG else quote.ask


def unrealized_pnl(position: Mt5Position, quote: QuoteIn) -> float:
    price, entry = closing_price(position, quote), position.entry_price
    gap = price - entry if position.side == Side.LONG else entry - price
    return gap * position.quantity * quote.account_rate

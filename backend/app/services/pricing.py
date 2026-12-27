"""Prix utilises par le gilet : le flux en direct, avec un repli sur la derniere bougie.

Un actif retire du suivi (paire arretee par la plateforme, changement de devise) n'aura
plus jamais de prix en direct. Sans repli, le trader ne pourrait plus ni fermer sa
position, ni en ouvrir une autre, ni changer ses limites."""

from collections.abc import Iterable
from datetime import datetime

from sqlmodel import Session

from app.core.config import get_settings
from app.feed.bus import Price
from app.feed.latest import PriceReader, price_unavailable
from app.models.base import as_utc
from app.services.market import CANDLE_DURATIONS, Timeframe, active_symbols, read_candles

TIMEFRAME: Timeframe = "1h"


def last_known_prices(
    session: Session, price_reader: PriceReader, symbols: Iterable[str]
) -> dict[str, Price]:
    """Pour afficher : dernier prix connu, sinon derniere cloture. Un symbole sans l'un
    ni l'autre est absent du resultat."""
    wanted = set(symbols)
    found = price_reader.last_known(wanted)
    for symbol in wanted - found.keys():
        candles = read_candles(session, symbol, TIMEFRAME, 1)
        if candles:
            closed_at = as_utc(candles[0].ts) + CANDLE_DURATIONS[TIMEFRAME]
            found[symbol] = Price(
                symbol=symbol, price=candles[0].close, ts=closed_at, source=candles[0].source
            )
    return found


def available_prices(
    session: Session, price_reader: PriceReader, symbols: Iterable[str], now: datetime
) -> dict[str, Price]:
    """Prix du moment de chaque actif suivi ; un actif retire du suivi garde son dernier prix
    connu. Un symbole dont le prix manque ou est perime est absent du resultat."""
    wanted = set(symbols)
    live = wanted & set(active_symbols(session, get_settings().FEED_PROVIDER))
    return price_reader.available(live, now) | last_known_prices(
        session, price_reader, wanted - live
    )


def require_current_prices(
    session: Session, price_reader: PriceReader, symbols: Iterable[str], now: datetime
) -> dict[str, Price]:
    """Pour decider : tous ces prix (available_prices), ou 503 `price_unavailable`."""
    wanted = set(symbols)
    found = available_prices(session, price_reader, wanted, now)
    for symbol in sorted(wanted - found.keys()):
        raise price_unavailable(symbol)
    return found

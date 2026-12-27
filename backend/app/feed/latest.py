"""Dernier prix connu de chaque symbole, lu par les routes HTTP (synchrones).

Le service feed les ecrit dans Redis (app/feed/bus.py). Trois usages :
- `require_current` : prix du moment, pour controler, ouvrir ou fermer une position. Flux
  coupe ou prix de plus de MAX_AGE : refus, on ne decide pas sur un prix perime ;
- `available` : la meme regle sans refus, un prix perime est absent. Pour la surveillance
  des positions, ou un actif sans prix ne doit pas arreter les autres ;
- `last_known` : dernier prix connu, pour afficher un gain latent. Le front signale
  deja un flux coupe (message `status` de /ws/prices).
"""

from collections.abc import Iterable, Iterator
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import Depends, status
from pydantic import ValidationError
from redis import Redis
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.logging import log
from app.feed.bus import FEED_KEY, Price, last_price_key

MAX_AGE = timedelta(seconds=60)


def price_unavailable(symbol: str) -> ApiError:
    return ApiError(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "price_unavailable",
        f"Prix du moment indisponible pour {symbol}, reessayez dans un instant",
    )


class PriceReader:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    def last_known(self, symbols: Iterable[str]) -> dict[str, Price]:
        """Dernier prix connu ; un symbole sans prix est absent du resultat."""
        return self._read(symbols)[0]

    def require_current(self, symbols: Iterable[str], now: datetime) -> dict[str, Price]:
        """Prix du moment de chaque symbole, ou 503 `price_unavailable`."""
        wanted = sorted(set(symbols))
        found = self.available(wanted, now)
        for symbol in wanted:
            if symbol not in found:
                raise price_unavailable(symbol)
        return found

    def available(self, symbols: Iterable[str], now: datetime) -> dict[str, Price]:
        """Les prix du moment. Flux coupe : aucun. Prix trop vieux ou inconnu : absent."""
        prices, live = self._read(symbols)
        return {s: p for s, p in prices.items() if live and now - p.ts <= MAX_AGE}

    def _read(self, symbols: Iterable[str]) -> tuple[dict[str, Price], bool]:
        wanted = sorted(set(symbols))
        if not wanted:
            return {}, True
        try:
            live, *raw = self._redis.mget([FEED_KEY, *(last_price_key(s) for s in wanted)])
        except RedisError as exc:
            log.warning("prices.redis_unavailable", error=type(exc).__name__)
            return {}, False
        found = (_parse(s, r) for s, r in zip(wanted, raw, strict=True) if r is not None)
        return {p.symbol: p for p in found if p is not None}, live is not None


def _parse(symbol: str, raw: bytes | str) -> Price | None:
    """Un prix illisible (ecrit par une autre version du feed) vaut un prix absent :
    l'API repond price_unavailable, et le journal technique le dit."""
    try:
        return Price.model_validate_json(raw)
    except ValidationError:
        log.warning("prices.unreadable", symbol=symbol)
        return None


def get_price_reader() -> Iterator[PriceReader]:
    # Delai court : un Redis bloque ne doit pas bloquer la route.
    redis = Redis.from_url(get_settings().redis_url, socket_timeout=3, socket_connect_timeout=3)
    try:
        yield PriceReader(redis)
    finally:
        redis.close()


PriceReaderDep = Annotated[PriceReader, Depends(get_price_reader)]

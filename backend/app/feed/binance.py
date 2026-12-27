"""Prix en direct de Binance : flux public miniTicker, sans cle.

data-stream.binance.vision ne sert que les donnees de marche (pendant de
data-api.binance.vision pour l'historique). Une connexion porte tous les
symboles (flux combine, 1024 au plus). Binance pousse au plus un message par
seconde et par symbole, et coupe toute connexion au bout de 24 h : le runner
se reconnecte. Licence : les conditions de Binance limitent cet usage a la
beta (voir #177).
"""

import json
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from websockets.asyncio.client import ClientConnection, connect

from app.core.logging import log
from app.feed.bus import Price

SOURCE = "binance"
# Un miniTicker fait quelques centaines d'octets : au-dela, ce n'en est pas un.
MAX_MESSAGE_BYTES = 64 * 1024
# Fermeture a l'arret du service : ne pas attendre la reponse de Binance plus
# de 2 s (10 s par defaut, le delai de docker stop avant SIGKILL).
CLOSE_TIMEOUT = 2.0


def stream_url(base_url: str, symbols: Sequence[str]) -> str:
    """Flux combine des miniTickers : /stream?streams=btceur@miniTicker/..."""
    streams = "/".join(f"{symbol.lower()}@miniTicker" for symbol in symbols)
    return f"{base_url.rstrip('/')}/stream?streams={streams}"


def parse_message(raw: str | bytes) -> Price | None:
    """Message du flux combine -> Price ; None (journalise) s'il est inattendu."""
    try:
        data = json.loads(raw)["data"]
        if data.get("e") != "24hrMiniTicker":
            return None
        return Price(
            symbol=data["s"],
            price=float(data["c"]),
            ts=datetime.fromtimestamp(int(data["E"]) / 1000, UTC),
            source=SOURCE,
            open_24h=float(data["o"]),
        )
    except (ValueError, KeyError, TypeError, AttributeError):
        # ValueError couvre le JSON invalide et la validation pydantic (prix <= 0).
        log.warning("feed.bad_message", source=SOURCE)
        return None


async def _prices(ws: ClientConnection) -> AsyncIterator[Price]:
    async for raw in ws:
        price = parse_message(raw)
        if price is not None:
            yield price


class BinanceProvider:
    name = SOURCE

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url

    @asynccontextmanager
    async def connect(self, symbols: Sequence[str]) -> AsyncIterator[AsyncIterator[Price]]:
        url = stream_url(self.base_url, symbols)
        async with connect(url, max_size=MAX_MESSAGE_BYTES, close_timeout=CLOSE_TIMEOUT) as ws:
            yield _prices(ws)

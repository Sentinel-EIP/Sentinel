"""Boucle du service feed : connexion au fournisseur avec reprise, publication
des prix dans Redis une fois par seconde.

Trois taches tournent ensemble :
- consume : tient la connexion au fournisseur ouverte (reprise apres 1 s, puis
  attente doublee a chaque echec, 60 s au plus) et garde le dernier prix de
  chaque symbole ;
- publish_loop : chaque seconde, publie les prix qui ont change. Au plus un prix par
  seconde et par symbole quel que soit le rythme du fournisseur, et jamais de
  dernier prix perdu ;
- watch_symbols : relit les actifs suivis chaque minute ; si la liste change,
  tout repart avec la nouvelle.

A cote, deux surveillances (position_watch.py) : l'une ferme les positions simulees dont le
stop ou l'objectif est atteint, l'autre retient les limites de perte touchees. Separees :
un echec de la seconde ne retarde pas un stop.
"""

import asyncio
import signal
from collections.abc import Awaitable, Callable, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field

from redis.asyncio import Redis
from sqlmodel import Session

from app.core.config import get_settings
from app.core.logging import configure_logging, log
from app.core.sentry import init_sentry
from app.db.session import engine
from app.feed import bus
from app.feed.bus import Price
from app.feed.latest import get_price_reader
from app.feed.position_watch import run_auto_close, run_every_second, run_loss_watch
from app.feed.providers import PriceProvider, get_provider
from app.services.market import active_symbols

PUBLISH_EVERY = 1.0  # secondes
SYMBOLS_EVERY = 60.0
SYMBOLS_RETRY = 10.0  # base injoignable au demarrage
RETRY_MIN = 1.0
RETRY_MAX = 60.0

LoadSymbols = Callable[[], Awaitable[list[str]]]


@dataclass
class State:
    connected: bool = False
    # Dernier prix recu de chaque symbole depuis la derniere publication.
    unpublished: dict[str, Price] = field(default_factory=dict)


class SymbolsChangedError(Exception):
    """La liste des actifs suivis a change : on repart avec la nouvelle."""


async def consume(provider: PriceProvider, symbols: Sequence[str], state: State) -> None:
    delay = RETRY_MIN
    while True:
        error = "closed"  # fin normale du flux (Binance coupe au bout de 24 h)
        try:
            async with provider.connect(symbols) as prices:
                log.info("feed.connected", source=provider.name, symbols=len(symbols))
                async for price in prices:
                    # Au premier prix, pas a la connexion : Redis garde encore ceux d'avant la
                    # coupure, et la surveillance fermerait une position sur un prix depasse.
                    state.connected = True
                    state.unpublished[price.symbol] = price
                    delay = RETRY_MIN
        except Exception as exc:  # noqa: BLE001 - reseau ou fournisseur : on reprend
            error = type(exc).__name__
        finally:
            state.connected = False
        log.warning("feed.disconnected", source=provider.name, error=error, retry_in=delay)
        await asyncio.sleep(delay)
        delay = min(delay * 2, RETRY_MAX)


async def publish_loop(redis: Redis, state: State, source: str) -> None:
    task = asyncio.current_task()
    assert task is not None  # noqa: S101 - affine le type pour mypy, jamais faux
    while True:
        await asyncio.sleep(PUBLISH_EVERY)
        prices, state.unpublished = list(state.unpublished.values()), {}
        try:
            await bus.publish(redis, prices, state.connected, source)
        except Exception as exc:  # noqa: BLE001 - Redis indisponible : seconde perdue
            log.warning("feed.publish_failed", error=type(exc).__name__)
        # Une annulation (arret du service) arrivee pendant l'ecriture peut etre
        # absorbee par le client Redis : sans ce controle, la boucle tournerait
        # jusqu'a ce que Docker tue le conteneur.
        if task.cancelling():
            raise asyncio.CancelledError


async def watch_symbols(load: LoadSymbols, symbols: list[str]) -> None:
    while True:
        await asyncio.sleep(SYMBOLS_EVERY)
        try:
            current = await load()
        except Exception as exc:  # noqa: BLE001 - base injoignable : on garde la liste
            log.warning("feed.symbols_unavailable", error=type(exc).__name__)
            continue
        if current != symbols:
            raise SymbolsChangedError


async def run(provider: PriceProvider, redis: Redis, load: LoadSymbols) -> None:
    """Tourne jusqu'a son annulation (arret du service)."""
    while True:
        try:
            symbols = await load()
        except Exception as exc:  # noqa: BLE001 - base pas encore prete
            log.warning("feed.symbols_unavailable", error=type(exc).__name__)
            await asyncio.sleep(SYMBOLS_RETRY)
            continue
        if not symbols:
            log.warning("feed.no_symbols", source=provider.name)
        state = State()
        try:
            async with asyncio.TaskGroup() as tasks:
                tasks.create_task(publish_loop(redis, state, provider.name))
                tasks.create_task(watch_symbols(load, symbols))
                if symbols:
                    tasks.create_task(consume(provider, symbols, state))
        except* SymbolsChangedError:
            log.info("feed.symbols_changed", source=provider.name)


def _active_symbols(source: str) -> list[str]:
    with Session(engine) as session:
        return active_symbols(session, source)


async def serve() -> None:
    """Service feed : tourne jusqu'a SIGTERM (arret du conteneur)."""
    settings = get_settings()
    provider = get_provider(settings)
    redis = Redis.from_url(settings.redis_url)
    task = asyncio.current_task()
    assert task is not None  # noqa: S101 - affine le type pour mypy, jamais faux
    # python est le processus 1 du conteneur : sans gestionnaire, il ignorerait
    # SIGTERM et Docker le tuerait au bout de 10 s.
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, task.cancel)

    async def load() -> list[str]:
        return await asyncio.to_thread(_active_symbols, provider.name)

    log.info("feed.startup", source=provider.name)
    try:
        with contextmanager(get_price_reader)() as price_reader:
            await asyncio.gather(
                run(provider, redis, load),
                run_every_second(lambda: asyncio.to_thread(run_auto_close, price_reader)),
                run_every_second(lambda: asyncio.to_thread(run_loss_watch, price_reader), "losses"),
            )
    except asyncio.CancelledError:
        log.info("feed.stopped", source=provider.name)
    finally:
        try:
            # Les clients apprennent tout de suite que les prix s'arretent.
            await redis.delete(bus.FEED_KEY)
        except Exception as exc:  # noqa: BLE001 - Redis deja parti : la cle expirera
            log.warning("feed.publish_failed", error=type(exc).__name__)
        await redis.aclose()


def main() -> None:
    configure_logging()
    init_sentry()
    asyncio.run(serve())

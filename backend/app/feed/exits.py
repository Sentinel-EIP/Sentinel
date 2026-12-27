"""Surveille chaque seconde les positions simulees : stops, objectifs et limites de perte.

Dans le service feed, pas dans le worker : les prix y arrivent chaque seconde, et une
chute breve qui touche un stop ou une limite serait manquee par une tache lancee de
temps en temps."""

import asyncio
from collections.abc import Awaitable, Callable

from sqlmodel import Session

from app.core.logging import log
from app.db.session import engine
from app.feed.latest import LatestPrices
from app.services.auto_close import close_triggered_positions
from app.services.loss_watch import record_reached_limits

CHECK_EVERY = 1.0  # secondes, comme la publication des prix
RETRY_AFTER = 10.0  # base injoignable : ne pas journaliser l'echec chaque seconde


def close_now(prices: LatestPrices) -> None:
    with Session(engine) as session:
        close_triggered_positions(session, prices)


def note_now(prices: LatestPrices) -> None:
    with Session(engine) as session:
        record_reached_limits(session, prices)


async def watch_exits(check: Callable[[], Awaitable[None]], what: str = "exits") -> None:
    """Tourne jusqu'a son annulation. Un echec n'arrete ni la surveillance ni les prix."""
    while True:
        await asyncio.sleep(CHECK_EVERY)
        try:
            await check()
        except Exception as exc:  # noqa: BLE001 - base injoignable : on reessaie
            log.warning(f"feed.{what}_failed", error=type(exc).__name__, retry_in=RETRY_AFTER)
            await asyncio.sleep(RETRY_AFTER)

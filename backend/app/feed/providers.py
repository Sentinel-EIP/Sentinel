"""Fournisseurs de prix en direct : un module par source, meme interface.

Ajouter une source (Twelve Data, prix du courtier par le pont MT5...) : ecrire
un module qui respecte PriceProvider, sur le modele de binance.py, l'ajouter a
PROVIDERS, puis FEED_PROVIDER=<nom>. Ni l'API, ni le front, ni la base ne
changent : ils ne voient que des Price (app/feed/bus.py).
"""

from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import AbstractAsyncContextManager
from typing import Protocol

from app.core.config import Settings
from app.feed.binance import BinanceProvider
from app.feed.bus import Price


class PriceProvider(Protocol):
    # Nom de la source, egal a Asset.source des actifs qu'elle diffuse.
    name: str

    def connect(self, symbols: Sequence[str]) -> AbstractAsyncContextManager[AsyncIterator[Price]]:
        """Ouvre UNE connexion au flux de ces symboles et rend l'iterateur des prix.

        Entrer dans le bloc `async with` vaut connexion etablie ; une coupure
        leve une exception ou termine l'iteration. La reprise est l'affaire de
        l'appelant (runner.py), pas du fournisseur."""
        ...


PROVIDERS: dict[str, Callable[[Settings], PriceProvider]] = {
    "binance": lambda settings: BinanceProvider(settings.BINANCE_STREAM_URL),
}


def get_provider(settings: Settings) -> PriceProvider:
    try:
        factory = PROVIDERS[settings.FEED_PROVIDER]
    except KeyError:
        known = ", ".join(sorted(PROVIDERS))
        raise ValueError(f"FEED_PROVIDER inconnu : {settings.FEED_PROVIDER} ({known})") from None
    return factory(settings)

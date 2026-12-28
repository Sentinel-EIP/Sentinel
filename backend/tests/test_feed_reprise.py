"""Reprise du flux de prix apres une coupure (app/feed/runner.py)."""

import asyncio
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import fakeredis
import pytest

from app.feed import bus, runner
from app.feed.bus import Price
from app.feed.latest import PriceReader
from tests.gilet_outils import BTC


class QueueProvider:
    """Une connexion ouverte : les prix arrivent quand le test les met dans la file."""

    name = "binance"

    def __init__(self) -> None:
        self.queue: asyncio.Queue[Price] = asyncio.Queue()
        self.connected = asyncio.Event()

    @asynccontextmanager
    async def connect(self, symbols: Sequence[str]) -> AsyncIterator[AsyncIterator[Price]]:
        async def prices() -> AsyncIterator[Price]:
            while True:
                yield await self.queue.get()

        self.connected.set()
        yield prices()


def price(value: float) -> Price:
    return Price(symbol=BTC, price=value, ts=datetime.now(UTC), source="binance")


async def test_un_prix_d_avant_la_coupure_n_est_pas_un_prix_du_moment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reconnecte sans avoir encore rien recu, Redis ne garde que le prix d'avant la coupure.
    S'il passait pour le prix du moment, un stop se fermerait sur un prix depasse, et une
    limite serait retenue jusqu'a minuit pour une perte qui n'existe plus."""
    monkeypatch.setattr(runner, "PUBLISH_EVERY", 0.01)
    server = fakeredis.FakeServer()
    redis = fakeredis.FakeAsyncRedis(server=server)
    reader = PriceReader(fakeredis.FakeRedis(server=server))

    def current() -> list[float]:
        return [p.price for p in reader.available([BTC], datetime.now(UTC)).values()]

    await bus.publish(redis, [price(940)], False, "binance")  # le dernier avant la coupure
    provider, state = QueueProvider(), runner.State()
    async with asyncio.timeout(5), asyncio.TaskGroup() as tasks:
        running = [
            tasks.create_task(runner.consume(provider, [BTC], state)),
            tasks.create_task(runner.publish_loop(redis, state, "binance")),
        ]
        await provider.connected.wait()
        await asyncio.sleep(0.1)  # plusieurs publications
        assert current() == []
        provider.queue.put_nowait(price(1_000))
        while not current():
            await asyncio.sleep(0.01)
        assert current() == [1_000]
        for task in running:
            task.cancel()
    await redis.aclose()

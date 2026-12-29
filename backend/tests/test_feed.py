"""Service feed : lecture du flux Binance, publication dans Redis, reprise."""

import asyncio
import json
import os
import signal
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import fakeredis
import pytest
from websockets.asyncio.server import ServerConnection, serve

from app.core.config import Settings
from app.feed import bus, runner
from app.feed.binance import BinanceProvider, parse_message, stream_url
from app.feed.bus import Price
from app.feed.providers import get_provider

TS = datetime(2026, 12, 3, 18, 0, tzinfo=UTC)


def mini_ticker(symbol: str = "BTCEUR", close: str = "91234.5", open_: str = "90100") -> str:
    data = {"e": "24hrMiniTicker", "E": 1796320800000, "s": symbol, "c": close, "o": open_}
    return json.dumps({"stream": f"{symbol.lower()}@miniTicker", "data": data})


def price(symbol: str = "BTCEUR", value: float = 100.0) -> Price:
    return Price(symbol=symbol, price=value, ts=TS, source="binance")


# ---------------------------------------------------------------- Binance
def test_stream_url() -> None:
    assert stream_url("wss://x.test/", ["BTCEUR", "ETHEUR"]) == (
        "wss://x.test/stream?streams=btceur@miniTicker/etheur@miniTicker"
    )


def test_parse_message() -> None:
    p = parse_message(mini_ticker())
    assert p is not None
    assert (p.symbol, p.price, p.open_24h, p.source) == ("BTCEUR", 91234.5, 90100.0, "binance")
    assert p.ts == datetime.fromtimestamp(1796320800, UTC)


@pytest.mark.parametrize(
    "raw",
    [
        "pas du json",
        json.dumps({"result": None, "id": 1}),  # reponse a une commande, pas un prix
        json.dumps({"data": "texte"}),
        mini_ticker(close="0"),  # prix nul : rejete
        mini_ticker(close="abc"),
    ],
)
def test_parse_message_invalide(raw: str) -> None:
    assert parse_message(raw) is None


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity"])
@pytest.mark.parametrize("field", ["c", "o"])
def test_parse_message_valeur_non_finie(field: str, value: str) -> None:
    """Un prix infini serait ecrit `null` dans Redis : toute la liste de la seconde devenait
    illisible, et les autres actifs perdaient aussi leur prix."""
    data = {"e": "24hrMiniTicker", "E": 1764784800000, "s": "BTCUSDC", "c": "91000", "o": "90000"}
    assert parse_message(json.dumps({"data": data})) is not None
    assert parse_message(json.dumps({"data": data | {field: value}})) is None


def test_parse_message_autre_evenement() -> None:
    assert parse_message(json.dumps({"data": {"e": "trade", "s": "BTCEUR"}})) is None


async def test_binance_bout_en_bout() -> None:
    """Le module se connecte au flux combine et rend des Price."""
    paths: list[str] = []

    async def handler(ws: ServerConnection) -> None:
        assert ws.request is not None
        paths.append(ws.request.path)
        await ws.send(mini_ticker("BTCEUR", "100"))
        await ws.send("ignore")
        await ws.send(mini_ticker("ETHEUR", "50"))

    async with serve(handler, "127.0.0.1", 0) as server:
        port = next(iter(server.sockets)).getsockname()[1]
        provider = BinanceProvider(f"ws://127.0.0.1:{port}")
        async with provider.connect(["BTCEUR", "ETHEUR"]) as prices:
            received = [p async for p in prices]
    assert [(p.symbol, p.price) for p in received] == [("BTCEUR", 100.0), ("ETHEUR", 50.0)]
    assert paths == ["/stream?streams=btceur@miniTicker/etheur@miniTicker"]


def test_get_provider() -> None:
    assert isinstance(get_provider(Settings(FEED_PROVIDER="binance")), BinanceProvider)
    with pytest.raises(ValueError, match="FEED_PROVIDER inconnu"):
        get_provider(Settings(FEED_PROVIDER="inconnu"))


# ---------------------------------------------------------------- Redis
async def test_publish_et_relecture() -> None:
    redis = fakeredis.FakeAsyncRedis()
    pubsub = redis.pubsub()
    await pubsub.subscribe(bus.PRICES_CHANNEL)
    await pubsub.get_message(timeout=1)  # confirmation d'abonnement

    await bus.publish(redis, [price("BTCEUR", 1), price("ETHEUR", 2)], True, "binance")
    message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1)
    assert message is not None
    assert [p.symbol for p in bus.decode(message["data"])] == ["BTCEUR", "ETHEUR"]
    assert await bus.feed_live(redis)
    assert await redis.ttl(bus.FEED_KEY) <= bus.FEED_TTL
    last = await bus.last_prices(redis, ["ETHEUR", "SOLEUR"])
    assert [(p.symbol, p.price) for p in last] == [("ETHEUR", 2.0)]
    assert await bus.last_prices(redis, []) == []

    # Flux coupe, aucun prix : rien n'est diffuse et l'etat passe a indisponible.
    await bus.publish(redis, [], False, "binance")
    assert await pubsub.get_message(ignore_subscribe_messages=True, timeout=0.1) is None
    assert not await bus.feed_live(redis)
    await pubsub.aclose()
    await redis.aclose()


# ---------------------------------------------------------------- runner
class FakeProvider:
    """Joue un scenario par connexion : liste de prix, ou exception levee."""

    name = "binance"

    def __init__(self, scenarios: list[Any]) -> None:
        self.scenarios = scenarios
        self.calls: list[list[str]] = []

    @asynccontextmanager
    async def connect(self, symbols: Sequence[str]) -> AsyncIterator[AsyncIterator[Price]]:
        self.calls.append(list(symbols))
        scenario = self.scenarios.pop(0) if self.scenarios else []
        if isinstance(scenario, Exception):
            raise scenario

        async def prices() -> AsyncIterator[Price]:
            for p in scenario:
                yield p
            await asyncio.sleep(3600)  # connexion ouverte, plus rien ne vient

        yield prices()


@pytest.fixture
def fast(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("PUBLISH_EVERY", "SYMBOLS_EVERY", "SYMBOLS_RETRY", "RETRY_MIN", "RETRY_MAX"):
        monkeypatch.setattr(runner, name, 0.01)


async def wait_for(condition: Any, timeout: float = 2.0) -> None:
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.005)


async def stop(task: asyncio.Task[None]) -> None:
    """Annule la tache et verifie qu'elle s'arrete vraiment (arret du service)."""
    task.cancel()
    done, _ = await asyncio.wait({task}, timeout=2)
    assert done, "la tache ignore son annulation"
    assert task.cancelled()


async def test_consume_reprend_apres_une_coupure(fast: None) -> None:
    provider = FakeProvider([OSError("reseau"), [price("BTCEUR", 1), price("BTCEUR", 2)]])
    state = runner.State()
    task = asyncio.create_task(runner.consume(provider, ["BTCEUR"], state))
    await wait_for(lambda: "BTCEUR" in state.unpublished)
    assert state.connected
    assert state.unpublished["BTCEUR"].price == 2.0  # seul le dernier prix compte
    assert len(provider.calls) == 2
    await stop(task)
    assert not state.connected


async def test_publish_une_fois_par_periode(fast: None) -> None:
    redis = fakeredis.FakeAsyncRedis()
    state = runner.State(connected=True, unpublished={"BTCEUR": price("BTCEUR", 3)})
    task = asyncio.create_task(runner.publish_loop(redis, state, "binance"))
    await wait_for(lambda: not state.unpublished)  # pris par la publication
    await asyncio.sleep(0.05)
    assert [p.price for p in await bus.last_prices(redis, ["BTCEUR"])] == [3.0]
    assert await bus.feed_live(redis)
    await stop(task)
    await redis.aclose()


async def test_publish_survit_a_redis_indisponible(fast: None) -> None:
    server = fakeredis.FakeServer()
    server.connected = False  # toute commande echoue (ConnectionError)
    redis = fakeredis.FakeAsyncRedis(server=server)
    state = runner.State(unpublished={"BTCEUR": price()})
    task = asyncio.create_task(runner.publish_loop(redis, state, "binance"))
    await wait_for(lambda: not state.unpublished)
    await asyncio.sleep(0.05)
    assert not task.done()  # l'erreur est journalisee, la boucle continue
    await stop(task)


async def test_publish_s_arrete_meme_si_redis_avale_l_annulation(
    fast: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """redis-py peut transformer l'annulation en erreur de connexion : le service
    doit quand meme s'arreter (docker stop), pas tourner jusqu'au SIGKILL."""
    writing = asyncio.Event()

    async def swallowing_publish(*_: Any) -> None:
        writing.set()
        try:
            await asyncio.sleep(3600)
        except asyncio.CancelledError:
            raise ConnectionError("connexion fermee") from None

    monkeypatch.setattr(bus, "publish", swallowing_publish)
    task = asyncio.create_task(runner.publish_loop(fakeredis.FakeAsyncRedis(), runner.State(), "x"))
    await writing.wait()
    await stop(task)


async def test_run_repart_quand_les_actifs_changent(fast: None) -> None:
    lists = [["BTCEUR"], ["BTCEUR"], ["BTCEUR", "ETHEUR"]]

    async def load() -> list[str]:
        return lists.pop(0) if len(lists) > 1 else lists[0]

    provider = FakeProvider([[price("BTCEUR")], [price("ETHEUR")]])
    redis = fakeredis.FakeAsyncRedis()
    task = asyncio.create_task(runner.run(provider, redis, load))
    await wait_for(lambda: len(provider.calls) >= 2)
    assert provider.calls[:2] == [["BTCEUR"], ["BTCEUR", "ETHEUR"]]
    await stop(task)
    await redis.aclose()


async def test_run_attend_la_base_et_les_actifs(fast: None) -> None:
    calls: list[str] = []

    async def load() -> list[str]:
        calls.append("load")
        if len(calls) in (1, 3):  # au demarrage, puis pendant la surveillance
            raise OSError("base injoignable")
        return []

    provider = FakeProvider([])
    redis = fakeredis.FakeAsyncRedis()
    task = asyncio.create_task(runner.run(provider, redis, load))
    await wait_for(lambda: len(calls) >= 4)
    assert provider.calls == []  # aucun actif : aucune connexion au fournisseur
    assert not await bus.feed_live(redis)
    await stop(task)
    await redis.aclose()


async def test_serve_s_arrete_sur_sigterm(monkeypatch: pytest.MonkeyPatch) -> None:
    server = fakeredis.FakeServer()
    redis = fakeredis.FakeAsyncRedis(server=server)
    await redis.set(bus.FEED_KEY, "binance")
    monkeypatch.setattr(runner.Redis, "from_url", lambda _url: redis)
    monkeypatch.setattr(runner, "_active_symbols", lambda source: [f"{source}-actifs"])
    loaded: list[str] = []
    started = asyncio.Event()

    async def fake_run(provider: Any, _redis: Any, load: Any) -> None:
        loaded.extend(await load())
        started.set()
        await asyncio.sleep(3600)

    monkeypatch.setattr(runner, "run", fake_run)
    task = asyncio.create_task(runner.serve())
    await started.wait()
    os.kill(os.getpid(), signal.SIGTERM)  # docker stop
    await asyncio.wait_for(task, 2)  # serve se termine sans erreur
    assert loaded == ["binance-actifs"]
    # Arret : l'etat du flux est efface tout de suite, pas apres FEED_TTL.
    assert not await fakeredis.FakeAsyncRedis(server=server).exists(bus.FEED_KEY)

"""Prix en direct par WebSocket (/ws/prices) : session, origine, abonnements."""

import json
import time
from collections.abc import AsyncIterator, Generator
from datetime import UTC, datetime

import fakeredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, select
from starlette.websockets import WebSocketDisconnect

from app.api.routes import live
from app.feed import bus
from app.models import Asset
from tests.conftest import register

TS = datetime(2026, 12, 3, 18, 0, tzinfo=UTC)
APP_ORIGIN = {"origin": "http://localhost:8080"}  # APP_URL par defaut


@pytest.fixture
def redis(client: TestClient) -> Generator[fakeredis.FakeRedis, None, None]:
    """Redis factice partage : la route l'utilise, le test y publie comme le feed."""
    server = fakeredis.FakeServer()

    async def fake_redis() -> AsyncIterator[fakeredis.FakeAsyncRedis]:
        r = fakeredis.FakeAsyncRedis(server=server)
        try:
            yield r
        finally:
            await r.aclose()

    client.app.dependency_overrides[live.get_redis] = fake_redis  # type: ignore[attr-defined]
    sync = fakeredis.FakeRedis(server=server)
    sync.set(bus.FEED_KEY, "binance")
    yield sync
    sync.close()


@pytest.fixture
def alice(client: TestClient, engine: Engine) -> None:
    """Alice connectee (cookie dans le client) et actifs suivis en base."""
    register(client, engine, "alice@example.com")
    with Session(engine) as s:
        for symbol in ("BTCEUR", "ETHEUR", "SOLEUR"):
            s.add(Asset(symbol=symbol, base=symbol[:3], quote="EUR", name=symbol))
        s.add(Asset(symbol="XRPEUR", base="XRP", quote="EUR", name="XRP", is_active=False))
        s.commit()


@pytest.fixture
def fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(live, "STATUS_EVERY", 0.01)
    monkeypatch.setattr(live, "SESSION_EVERY", 0.05)


def price(symbol: str, value: float) -> dict[str, object]:
    return bus.Price(symbol=symbol, price=value, ts=TS, source="binance").model_dump(mode="json")


def feed_publishes(redis: fakeredis.FakeRedis, *prices: dict[str, object]) -> None:
    redis.publish(bus.PRICES_CHANNEL, json.dumps(list(prices)))


def test_origine_etrangere_refusee(client: TestClient, alice: None, redis: object) -> None:
    with (
        pytest.raises(WebSocketDisconnect) as refused,
        client.websocket_connect("/ws/prices", headers={"origin": "https://pirate.example"}),
    ):
        pass  # pragma: no cover - la poignee de main echoue avant
    assert refused.value.code == 1008


def test_sans_session(client: TestClient, redis: object) -> None:
    with client.websocket_connect("/ws/prices", headers=APP_ORIGIN) as ws:
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
    assert closed.value.code == live.CLOSE_UNAUTHORIZED


def test_abonnements_et_prix(client: TestClient, alice: None, redis: fakeredis.FakeRedis) -> None:
    redis.set(bus.last_price_key("ETHEUR"), json.dumps(price("ETHEUR", 2000)))
    with client.websocket_connect("/ws/prices", headers=APP_ORIGIN) as ws:
        assert ws.receive_json() == {"type": "status", "feed": "live"}

        ws.send_json({"type": "subscribe", "symbols": ["BTCEUR", "ETHEUR", "XRPEUR", "DOGEEUR"]})
        error = ws.receive_json()
        assert (error["type"], error["code"]) == ("error", "unknown_symbol")
        assert "DOGEEUR, XRPEUR" in error["message"]  # inconnu, ou plus suivi
        assert ws.receive_json() == {"type": "subscriptions", "symbols": ["BTCEUR", "ETHEUR"]}
        # Dernier prix connu, envoye des l'abonnement.
        assert ws.receive_json() == {"type": "price", **price("ETHEUR", 2000)}

        # Seuls les symboles suivis sont relayes (SOLEUR ne l'est pas).
        feed_publishes(redis, price("SOLEUR", 150), price("BTCEUR", 90000))
        assert ws.receive_json() == {"type": "price", **price("BTCEUR", 90000)}

        ws.send_json({"type": "unsubscribe", "symbols": ["BTCEUR"]})
        assert ws.receive_json() == {"type": "subscriptions", "symbols": ["ETHEUR"]}
        feed_publishes(redis, price("BTCEUR", 91000), price("ETHEUR", 2100))
        assert ws.receive_json() == {"type": "price", **price("ETHEUR", 2100)}


def test_messages_invalides(client: TestClient, alice: None, redis: fakeredis.FakeRedis) -> None:
    with client.websocket_connect("/ws/prices", headers=APP_ORIGIN) as ws:
        ws.receive_json()  # etat du flux
        for bad in ("pas du json", '{"type": "subscribe", "symbols": []}', '{"type": "x"}'):
            ws.send_text(bad)
            assert ws.receive_json()["code"] == "invalid_message"
        ws.send_bytes(b"binaire")
        assert ws.receive_json()["code"] == "invalid_message"
        # Un message illisible sur le canal Redis est ignore, pas fatal.
        ws.send_json({"type": "subscribe", "symbols": ["BTCEUR"]})
        assert ws.receive_json()["type"] == "subscriptions"
        redis.publish(bus.PRICES_CHANNEL, "pas une liste de prix")
        feed_publishes(redis, price("BTCEUR", 1))
        assert ws.receive_json() == {"type": "price", **price("BTCEUR", 1)}


def test_trop_de_symboles(
    client: TestClient, alice: None, redis: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live, "MAX_SYMBOLS", 1)
    with client.websocket_connect("/ws/prices", headers=APP_ORIGIN) as ws:
        ws.receive_json()
        ws.send_json({"type": "subscribe", "symbols": ["BTCEUR", "ETHEUR"]})
        assert ws.receive_json()["code"] == "too_many_symbols"
        assert ws.receive_json() == {"type": "subscriptions", "symbols": []}


def test_etat_du_flux(
    client: TestClient, alice: None, redis: fakeredis.FakeRedis, fast: None
) -> None:
    redis.delete(bus.FEED_KEY)
    with client.websocket_connect("/ws/prices", headers=APP_ORIGIN) as ws:
        assert ws.receive_json() == {"type": "status", "feed": "unavailable"}
        redis.set(bus.FEED_KEY, "binance")
        assert ws.receive_json() == {"type": "status", "feed": "live"}


def test_flux_calme_l_etat_est_repete(
    client: TestClient,
    alice: None,
    redis: fakeredis.FakeRedis,
    fast: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Aucun prix et aucun changement : sans message regulier, le navigateur ne distingue pas
    un marche calme d'une connexion morte, et garde un vieux prix « en direct »."""
    monkeypatch.setattr(live, "STATUS_REPEAT", 0.05)
    with client.websocket_connect("/ws/prices", headers=APP_ORIGIN) as ws:
        for _ in range(3):
            assert ws.receive_json() == {"type": "status", "feed": "live"}
        # Un changement part tout de suite, sans attendre la prochaine repetition.
        monkeypatch.setattr(live, "STATUS_REPEAT", 3600)
        redis.delete(bus.FEED_KEY)
        while (status := ws.receive_json())["feed"] == "live":
            pass  # une repetition deja partie
        assert status == {"type": "status", "feed": "unavailable"}


def test_l_etat_n_est_pas_repete_a_chaque_controle(
    client: TestClient, alice: None, redis: fakeredis.FakeRedis, fast: None
) -> None:
    """Le flux est controle souvent, mais l'etat n'est renvoye que toutes les STATUS_REPEAT s."""
    with client.websocket_connect("/ws/prices", headers=APP_ORIGIN) as ws:
        assert ws.receive_json()["type"] == "status"
        time.sleep(0.2)  # une vingtaine de controles
        ws.send_json({"type": "unsubscribe", "symbols": ["BTCEUR"]})
        assert ws.receive_json() == {"type": "subscriptions", "symbols": []}


def test_session_terminee_en_cours_de_route(
    client: TestClient, alice: None, redis: object, fast: None
) -> None:
    with client.websocket_connect("/ws/prices", headers=APP_ORIGIN) as ws:
        ws.receive_json()
        assert client.post("/auth/logout").status_code == 204
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
    assert closed.value.code == live.CLOSE_UNAUTHORIZED


def test_compte_desactive_en_cours_de_route(
    client: TestClient, engine: Engine, alice: None, redis: object, fast: None
) -> None:
    admin = TestClient(client.app)
    register(admin, engine, "admin@example.com", is_admin=True)
    alice_id = client.get("/users/me").json()["id"]
    with client.websocket_connect("/ws/prices", headers=APP_ORIGIN) as ws:
        ws.receive_json()
        assert admin.post(f"/admin/users/{alice_id}/deactivate").status_code == 204
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
    assert closed.value.code == live.CLOSE_UNAUTHORIZED


def test_actif_retire_du_suivi(
    client: TestClient, alice: None, redis: object, fast: None, engine: Engine
) -> None:
    with client.websocket_connect("/ws/prices", headers=APP_ORIGIN) as ws:
        ws.receive_json()
        ws.send_json({"type": "subscribe", "symbols": ["BTCEUR"]})
        assert ws.receive_json() == {"type": "subscriptions", "symbols": ["BTCEUR"]}
        with Session(engine) as s:
            asset = s.exec(select(Asset).where(Asset.symbol == "BTCEUR")).one()
            asset.is_active = False
            s.add(asset)
            s.commit()
        assert ws.receive_json() == {"type": "subscriptions", "symbols": []}


def test_actif_remis_apres_un_retrait(
    client: TestClient, alice: None, redis: fakeredis.FakeRedis, fast: None, engine: Engine
) -> None:
    """Le navigateur ne renvoie pas sa demande : ses prix doivent reprendre seuls."""

    def set_active(active: bool) -> None:
        with Session(engine) as s:
            s.exec(select(Asset).where(Asset.symbol == "BTCEUR")).one().is_active = active
            s.commit()

    with client.websocket_connect("/ws/prices", headers=APP_ORIGIN) as ws:
        ws.receive_json()
        ws.send_json({"type": "subscribe", "symbols": ["BTCEUR", "ETHEUR"]})
        ws.receive_json()
        set_active(False)
        assert ws.receive_json() == {"type": "subscriptions", "symbols": ["ETHEUR"]}
        feed_publishes(redis, price("BTCEUR", 1), price("ETHEUR", 2))
        assert ws.receive_json() == {"type": "price", **price("ETHEUR", 2)}
        set_active(True)
        assert ws.receive_json() == {"type": "subscriptions", "symbols": ["BTCEUR", "ETHEUR"]}
        feed_publishes(redis, price("BTCEUR", 3))
        assert ws.receive_json() == {"type": "price", **price("BTCEUR", 3)}


def test_un_dernier_prix_illisible_ne_coupe_pas_le_flux(
    client: TestClient, alice: None, redis: fakeredis.FakeRedis
) -> None:
    redis.set(bus.last_price_key("BTCEUR"), '{"ancien": "format"}')
    redis.set(bus.last_price_key("ETHEUR"), json.dumps(price("ETHEUR", 2000)))
    with client.websocket_connect("/ws/prices", headers=APP_ORIGIN) as ws:
        ws.receive_json()
        ws.send_json({"type": "subscribe", "symbols": ["BTCEUR", "ETHEUR"]})
        assert ws.receive_json()["type"] == "subscriptions"
        assert ws.receive_json() == {"type": "price", **price("ETHEUR", 2000)}


def test_plus_de_cinquante_symboles_d_un_coup(
    client: TestClient, alice: None, redis: object
) -> None:
    """Le message dit la vraie raison (contrat : too_many_symbols), pas invalid_message."""
    with client.websocket_connect("/ws/prices", headers=APP_ORIGIN) as ws:
        ws.receive_json()
        symbols = ["BTCEUR", *(f"COIN{i}" for i in range(50))]
        ws.send_json({"type": "subscribe", "symbols": symbols})
        codes = [ws.receive_json().get("code") for _ in range(2)]
        assert "invalid_message" not in codes


def test_redis_indisponible(client: TestClient, alice: None) -> None:
    server = fakeredis.FakeServer()
    server.connected = False

    async def broken_redis() -> AsyncIterator[fakeredis.FakeAsyncRedis]:
        yield fakeredis.FakeAsyncRedis(server=server)

    client.app.dependency_overrides[live.get_redis] = broken_redis  # type: ignore[attr-defined]
    with client.websocket_connect("/ws/prices", headers=APP_ORIGIN) as ws:
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
    assert closed.value.code == 1011

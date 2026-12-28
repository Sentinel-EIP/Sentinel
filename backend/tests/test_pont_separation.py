"""La simulation et MetaTrader sont separes : une position MT5 ne change rien au compte simule,
ni a ses limites, et l'inverse (decide le 28/12)."""

from typing import Any

import pytest
from fakeredis import FakeRedis
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, select

from app.models import Asset
from tests.faux_ea import pair
from tests.gilet_outils import SAFE_ORDER_BODY, FakeFeed, seed_position

SIMULATION = ("/portfolio/account", "/portfolio/positions", "/risk/rules", "/risk/behavior")


def simulation(client: TestClient) -> list[Any]:
    return [client.get(path).json() for path in SIMULATION] + [
        client.post("/risk/check", json=SAFE_ORDER_BODY).json()["violations"]
    ]


def test_une_grosse_perte_sur_mt5_ne_touche_pas_la_simulation(
    trader: TestClient, mt5_redis: FakeRedis, engine: Engine
) -> None:
    seed_position(engine)
    before = simulation(trader)
    ea = pair(trader).start()
    for _ in range(9):  # plus que la limite de trades du jour
        ea.open()
    ea.set_price(100)
    ea.close(next(iter(ea.positions)))
    ea.sync()
    assert len(trader.get("/mt5/positions").json()) == 9
    assert simulation(trader) == before


def test_une_position_simulee_n_apparait_pas_dans_mt5(
    trader: TestClient, mt5_redis: FakeRedis, engine: Engine
) -> None:
    seed_position(engine)
    pair(trader).start()
    assert trader.get("/mt5/positions").json() == []


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("BTCUSD", "BTCUSDC"),
        ("BTCUSD.m", "BTCUSDC"),
        ("#BTCUSD", "BTCUSDC"),
        ("BTCUSDm", "BTCUSDC"),
        ("BTCUSDT", "BTCUSDC"),
        ("btcusd_raw", "BTCUSDC"),
        ("ETHUSD.pro", "ETHUSDC"),
        ("BTCEUR", None),  # une autre devise : les prix ne se comparent pas
        ("EURUSD", None),
        ("XBTCUSD", None),
        ("BTC", None),
    ],
)
def test_le_nom_du_courtier_mene_a_l_actif_de_sentinel(
    feed: FakeFeed, engine: Engine, name: str, expected: str | None
) -> None:
    from app.broker.symbols import sentinel_symbol

    with Session(engine) as s:
        assert sentinel_symbol(name, s.exec(select(Asset)).all()) == expected

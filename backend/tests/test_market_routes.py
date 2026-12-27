from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session

from app.models import Asset, Candle
from app.services.market import upsert_candles

START = datetime(2026, 10, 1, tzinfo=UTC)


def seed_candles(engine: Engine, symbol: str = "BTCEUR", n: int = 30) -> None:
    with Session(engine) as s:
        upsert_candles(
            s,
            [
                Candle(
                    symbol=symbol,
                    timeframe="1h",
                    ts=START + timedelta(hours=i),
                    open=100 + i,
                    high=101 + i,
                    low=99 + i,
                    close=100.5 + i,
                    volume=1,
                )
                for i in range(n)
            ],
        )


def test_symboles(client: TestClient, engine: Engine, logged_in_as_alice: dict[str, str]) -> None:
    add_asset(engine)
    add_asset(engine, "ETHEUR")
    add_asset(engine, "XRPEUR", is_active=False)
    seed_candles(engine)
    seed_candles(engine, "ETHEUR", 5)
    seed_candles(engine, "XRPEUR", 5)  # desactive : ses bougies restent, il n'est plus liste
    body = client.get("/market/symbols", headers=logged_in_as_alice).json()
    assert [(s["symbol"], s["count"]) for s in body] == [("BTCEUR", 30), ("ETHEUR", 5)]
    assert body[0]["last"].startswith("2026-10-02T05:00:00")
    # Historique continu mais ancien : rien ne manque, la collecte ne suit plus.
    assert (body[0]["missing"], body[0]["stale"]) == (0, True)


def test_historique_incomplet(
    client: TestClient, engine: Engine, logged_in_as_alice: dict[str, str]
) -> None:
    add_asset(engine)
    seed_candles(engine)
    with Session(engine) as s:
        for hour in (3, 4, 10):
            s.delete(s.get_one(Candle, ("BTCEUR", "1h", START + timedelta(hours=hour))))
        s.commit()
    body = client.get("/market/symbols", headers=logged_in_as_alice).json()
    assert (body[0]["count"], body[0]["missing"]) == (27, 3)


def test_historique_a_jour(
    client: TestClient, engine: Engine, logged_in_as_alice: dict[str, str]
) -> None:
    add_asset(engine)
    now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    with Session(engine) as s:
        upsert_candles(
            s,
            [
                Candle(
                    symbol="BTCEUR",
                    timeframe="1h",
                    ts=now - timedelta(hours=h),
                    open=100,
                    high=101,
                    low=99,
                    close=100,
                    volume=1,
                )
                for h in (1, 2)
            ],
        )
    body = client.get("/market/symbols", headers=logged_in_as_alice).json()
    assert (body[0]["missing"], body[0]["stale"]) == (0, False)


def test_bougies(client: TestClient, engine: Engine, logged_in_as_alice: dict[str, str]) -> None:
    seed_candles(engine)
    r = client.get("/market/candles?symbol=BTCEUR&limit=3", headers=logged_in_as_alice)
    assert r.status_code == 200
    assert [c["close"] for c in r.json()] == [127.5, 128.5, 129.5]

    end = (START + timedelta(hours=1)).isoformat()
    r = client.get(
        "/market/candles", params={"symbol": "BTCEUR", "end": end}, headers=logged_in_as_alice
    )
    assert [c["close"] for c in r.json()] == [100.5, 101.5]


def test_symbole_inconnu(
    client: TestClient, engine: Engine, logged_in_as_alice: dict[str, str]
) -> None:
    seed_candles(engine)
    for query in ["symbol=ETHEUR", "symbol=BTCEUR&timeframe=4h"]:
        r = client.get(f"/market/candles?{query}", headers=logged_in_as_alice)
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "not_found"

    # Symbole connu, mais rien avant `end` : liste vide, pas 404.
    end = (START - timedelta(days=1)).isoformat()
    r = client.get(
        "/market/candles", params={"symbol": "BTCEUR", "end": end}, headers=logged_in_as_alice
    )
    assert r.status_code == 200
    assert r.json() == []


def test_parametres_invalides(client: TestClient, logged_in_as_alice: dict[str, str]) -> None:
    for query in [
        "symbol=btc;drop",
        "symbol=BTCEUR&timeframe=3h",
        "symbol=BTCEUR&timeframe=1m",  # jamais collecte : refuse comme une unite inconnue
        "symbol=BTCEUR&limit=5000",
    ]:
        assert client.get(f"/market/candles?{query}", headers=logged_in_as_alice).status_code == 422


def test_authentification_requise(client: TestClient) -> None:
    assert client.get("/market/symbols").status_code == 401
    assert client.get("/market/candles?symbol=BTCEUR").status_code == 401


def add_asset(engine: Engine, symbol: str = "BTCEUR", is_active: bool = True) -> None:
    with Session(engine) as s:
        s.add(
            Asset(symbol=symbol, base=symbol[:3], quote="EUR", name="Bitcoin", is_active=is_active)
        )
        s.commit()


def test_liste_des_actifs(
    client: TestClient, engine: Engine, logged_in_as_alice: dict[str, str]
) -> None:
    add_asset(engine, "SOLEUR")
    add_asset(engine)
    add_asset(engine, "XRPEUR", is_active=False)
    seed_candles(engine)
    body = client.get("/market/assets", headers=logged_in_as_alice).json()
    # Actifs suivis seulement, par symbole ; SOLEUR n'a encore aucune bougie.
    assert [(a["symbol"], a["last_price"]) for a in body] == [
        ("BTCEUR", 129.5),
        ("SOLEUR", None),
    ]
    assert body[0]["timeframes"][0]["count"] == 30
    client.cookies.clear()
    assert client.get("/market/assets").status_code == 401


def test_detail_actif(
    client: TestClient, engine: Engine, logged_in_as_alice: dict[str, str]
) -> None:
    add_asset(engine)
    seed_candles(engine)
    body = client.get("/market/assets/BTCEUR", headers=logged_in_as_alice).json()
    assert (body["symbol"], body["name"], body["source"]) == ("BTCEUR", "Bitcoin", "binance")
    assert body["last_price"] == 129.5
    assert body["last_price_ts"].startswith("2026-10-02T05:00:00")
    assert [(t["timeframe"], t["count"]) for t in body["timeframes"]] == [("1h", 30)]


def test_detail_actif_sans_bougie(
    client: TestClient, engine: Engine, logged_in_as_alice: dict[str, str]
) -> None:
    add_asset(engine, "SOLEUR")
    body = client.get("/market/assets/SOLEUR", headers=logged_in_as_alice).json()
    assert (body["last_price"], body["last_price_ts"], body["timeframes"]) == (None, None, [])


def test_detail_actif_inconnu(client: TestClient, logged_in_as_alice: dict[str, str]) -> None:
    r = client.get("/market/assets/INCONNU", headers=logged_in_as_alice)
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"
    assert client.get("/market/assets/btc-eur", headers=logged_in_as_alice).status_code == 422


def test_detail_actif_exige_un_jeton(client: TestClient) -> None:
    assert client.get("/market/assets/BTCEUR").status_code == 401

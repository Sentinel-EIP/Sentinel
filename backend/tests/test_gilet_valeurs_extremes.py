"""Le gilet face a des valeurs extremes ou illisibles : une erreur claire, jamais une 500."""

import pytest
from fastapi.testclient import TestClient

from app.feed import bus
from tests.gilet_outils import BTC, SAFE_ORDER_BODY, FakeFeed, declare_capital, error_code

# Vente avec un stop tres loin : 1 000 000 x (1 000 000 000 - 1 000) en jeu, trop
# grand pour la base (12 chiffres avant la virgule).
HUGE_ORDER_BODY = SAFE_ORDER_BODY | {
    "side": "short",
    "quantity": 1_000_000,
    "stop_price": 1_000_000_000,
    "acknowledge_warnings": True,
}


@pytest.mark.parametrize("path", ["/risk/check", "/portfolio/positions"])
def test_montant_en_jeu_trop_grand_pour_la_base(trader: TestClient, path: str) -> None:
    r = trader.post(path, json=HUGE_ORDER_BODY)
    assert error_code(r) == (422, "validation_error")
    assert r.json()["error"]["details"][0]["loc"] == ["body", "quantity"]
    assert trader.get("/risk/checks").json() == []


def test_montant_en_jeu_juste_sous_la_limite(trader: TestClient) -> None:
    # 1 000 x (900 000 000 - 1 000) = 900 milliards : ca s'enregistre. Capital d'un
    # million, la valeur de la position : l'exposition totale ne la refuse pas.
    declare_capital(trader, 1_000_000)
    big = HUGE_ORDER_BODY | {"quantity": 1_000, "stop_price": 900_000_000}
    assert trader.post("/portfolio/positions", json=big).status_code == 201
    assert len(trader.get("/risk/checks").json()) == 1


@pytest.mark.parametrize("path", ["/risk/check", "/portfolio/positions"])
def test_montant_en_jeu_que_la_base_arrondirait_a_la_limite(trader: TestClient, path: str) -> None:
    """PostgreSQL garde 15 chiffres : 999 999 999 999,9997 y devient 1 000 milliards."""
    stop = 1_000 + 999_999_999_999.9997 / 1_001
    r = trader.post(path, json=HUGE_ORDER_BODY | {"quantity": 1_001, "stop_price": stop})
    assert error_code(r) == (422, "validation_error")


@pytest.mark.parametrize("position_id", [2**31, 2**63, -(2**31) - 1])
def test_identifiant_de_position_hors_de_la_base(trader: TestClient, position_id: int) -> None:
    r = trader.post(f"/portfolio/positions/{position_id}/close")
    assert error_code(r) == (422, "validation_error")


@pytest.mark.parametrize(
    "stored",
    [
        "pas du json",
        '{"symbol": "BTCUSDC", "price": 0, "ts": "2026-12-24T18:00:00Z", "source": "binance"}',
        # Sans fuseau, l'age du prix ne se calcule pas.
        '{"symbol": "BTCUSDC", "price": 1000, "ts": "2026-12-24T18:00:00", "source": "binance"}',
    ],
)
def test_un_prix_illisible_vaut_un_prix_absent(
    trader: TestClient, feed: FakeFeed, stored: str
) -> None:
    feed.redis.set(bus.last_price_key(BTC), stored)
    assert error_code(trader.post("/risk/check", json=SAFE_ORDER_BODY)) == (
        503,
        "price_unavailable",
    )


def test_les_heures_sont_en_utc(trader: TestClient) -> None:
    """Contrat, partie 1 : toute date de l'API est en UTC, y compris minuit a Paris."""
    change = {"value": 10, "mode": "block"}
    pending = trader.put("/risk/rules/max_daily_trades", json=change).json()["pending"]
    assert pending["effective_at"].endswith("Z")
    trader.put("/risk/rules/max_daily_trades", json={"value": 1, "mode": "block"})
    trader.post("/portfolio/positions", json=SAFE_ORDER_BODY)
    [violation] = trader.post("/risk/check", json=SAFE_ORDER_BODY).json()["violations"]
    assert violation["unblocks_at"].endswith("Z")
    # Un refus porte le meme controle, dans le meme format.
    details = trader.post("/portfolio/positions", json=SAFE_ORDER_BODY).json()["error"]["details"]
    assert details["price_ts"].endswith("Z")
    assert details["violations"] == [violation]
    [rule] = [r for r in trader.get("/risk/rules").json() if r["blocking"]]
    assert rule["blocked_until"].endswith("Z")

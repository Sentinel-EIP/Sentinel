"""Une position gagnante ne cache pas la perte d'une autre (docs/API.md, 5.1).

Capital de 10 000, limite de perte du jour par defaut : 3 % = 300, bloquer."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from tests.gilet_outils import BTC, ETH, SAFE, Feed, error_code, seed

ACCOUNT, POSITIONS = "/portfolio/account", "/portfolio/positions"


@pytest.fixture
def hedged(trader: TestClient, engine: Engine, feed: Feed) -> TestClient:
    """BTC achete 1 000, a 600 : -400. ETH achete 100 x 4, a 200 : +400."""
    seed(engine, stop_price=500)
    seed(engine, symbol=ETH, quantity=4, entry_price=100, stop_price=90)
    feed.price(BTC, 600)
    feed.price(ETH, 200)
    return trader


def loss_rule(client: TestClient) -> dict[str, Any]:
    [rule] = [r for r in client.get("/risk/rules").json() if r["kind"] == "max_daily_loss_pct"]
    return dict(rule)


def test_moins_400_et_plus_400_font_4_pour_cent_de_perte(hedged: TestClient) -> None:
    account = hedged.get(ACCOUNT).json()
    assert account["today"]["loss_pct"] == pytest.approx(4)
    # L'affichage du compte garde la vraie somme.
    assert account["unrealized_pnl"] == pytest.approx(0)
    assert account["equity"] == pytest.approx(10_000)


def test_la_perte_bloque_malgre_le_gain_de_l_autre(hedged: TestClient) -> None:
    order = SAFE | {"stop_price": 580}
    check = hedged.post("/risk/check", json=order).json()
    assert check["decision"] == "block"
    assert [v["kind"] for v in check["violations"]] == ["max_daily_loss_pct"]
    assert error_code(hedged.post(POSITIONS, json=order)) == (409, "risk_blocked")


def test_la_page_des_limites_dit_la_meme_chose(hedged: TestClient) -> None:
    assert (loss_rule(hedged)["reached"], loss_rule(hedged)["blocking"]) == (True, True)


def test_encaisser_le_gain_ne_leve_pas_un_blocage_deja_vu(hedged: TestClient) -> None:
    hedged.get(ACCOUNT)
    [winner] = [p for p in hedged.get(POSITIONS).json() if p["symbol"] == ETH]
    assert hedged.post(f"{POSITIONS}/{winner['id']}/close").status_code == 200
    assert loss_rule(hedged)["blocking"] is True


def test_deux_positions_perdantes_s_additionnent(
    trader: TestClient, engine: Engine, feed: Feed
) -> None:
    seed(engine, stop_price=500)
    seed(engine, symbol=ETH, quantity=2, entry_price=175, stop_price=90)
    feed.price(BTC, 850)  # -150
    feed.price(ETH, 100)  # -150
    assert trader.get(ACCOUNT).json()["today"]["loss_pct"] == pytest.approx(3)
    assert loss_rule(trader)["blocking"] is True


def test_deux_positions_gagnantes_ne_font_aucune_perte(
    trader: TestClient, engine: Engine, feed: Feed
) -> None:
    seed(engine)
    seed(engine, symbol=ETH, side="short", quantity=1, entry_price=300, stop_price=400)
    feed.price(BTC, 1_100)
    feed.price(ETH, 200)
    account = trader.get(ACCOUNT).json()
    assert (account["today"]["loss_pct"], account["unrealized_pnl"]) == (0, pytest.approx(200))

"""Un actif retire du suivi n'enferme pas le trader dans sa position (docs/API.md, 5.4) :
sans prix en direct, le dernier prix connu, sinon la derniere cloture, sert de repli."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session

from app.models import Candle, User
from tests.gilet_outils import (
    BTC,
    ETH,
    SAFE_ORDER_BODY,
    FakeFeed,
    error_code,
    seed_position,
    set_asset_active,
)

POSITIONS = "/portfolio/positions"


def candle(engine: Engine, symbol: str, close: float, hours_ago: int) -> None:
    ts = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(hours=hours_ago)
    with Session(engine) as s:
        s.add(
            Candle(
                symbol=symbol,
                timeframe="1h",
                ts=ts,
                open=close,
                high=close,
                low=close,
                close=close,
                volume=1,
            )
        )
        s.commit()


@pytest.fixture
def retired_asset_position_id(trader: TestClient, engine: Engine, feed: FakeFeed) -> int:
    """Une position ETH prise a 100 ; l'actif n'est plus suivi et n'a plus de prix."""
    pid = seed_position(engine, symbol=ETH, quantity=10, entry_price=100, stop_price=90)
    set_asset_active(engine, ETH)
    feed.redis.delete(f"prices:last:{ETH}")
    candle(engine, ETH, close=50, hours_ago=30)
    candle(engine, ETH, close=95, hours_ago=20)
    return pid


def test_on_ferme_a_la_derniere_cloture(trader: TestClient, retired_asset_position_id: int) -> None:
    r = trader.post(f"{POSITIONS}/{retired_asset_position_id}/close")
    assert r.status_code == 200, r.text
    assert (r.json()["exit_price"], r.json()["pnl"]) == (95, -50)


def test_le_dernier_prix_connu_passe_avant_la_cloture(
    trader: TestClient, feed: FakeFeed, retired_asset_position_id: int
) -> None:
    feed.set_price(ETH, 97, age=3_600)
    assert trader.post(f"{POSITIONS}/{retired_asset_position_id}/close").json()["exit_price"] == 97


def test_le_reste_du_compte_marche_encore(
    trader: TestClient, retired_asset_position_id: int
) -> None:
    assert trader.get("/portfolio/account").json()["unrealized_pnl"] == -50
    assert trader.get(POSITIONS).json()[0]["current_price"] == 95
    assert trader.get("/risk/rules").status_code == 200
    rule = {"value": 5, "mode": "block"}
    assert trader.put("/risk/rules/max_daily_trades", json=rule).status_code == 200
    assert trader.post(POSITIONS, json=SAFE_ORDER_BODY).status_code == 201  # un autre actif


def test_on_n_ouvre_plus_sur_un_actif_retire(
    trader: TestClient, retired_asset_position_id: int
) -> None:
    r = trader.post(POSITIONS, json=SAFE_ORDER_BODY | {"symbol": ETH, "stop_price": 90})
    assert error_code(r) == (404, "not_found")


def test_un_actif_encore_suivi_exige_un_prix_du_moment(
    trader: TestClient, engine: Engine, retired_asset_position_id: int
) -> None:
    # Coupure passagere : on attend le retour du flux, on ne decide pas sur une bougie.
    set_asset_active(engine, ETH, active=True)
    assert error_code(trader.post(f"{POSITIONS}/{retired_asset_position_id}/close")) == (
        503,
        "price_unavailable",
    )


def test_sans_prix_ni_bougie_le_refus_reste_clair(
    trader: TestClient, engine: Engine, feed: FakeFeed
) -> None:
    pid = seed_position(engine)
    set_asset_active(engine, BTC)
    feed.redis.delete(f"prices:last:{BTC}")
    assert error_code(trader.post(f"{POSITIONS}/{pid}/close")) == (503, "price_unavailable")


def test_compte_supprime_pendant_la_requete(trader: TestClient, engine: Engine) -> None:
    # La session a ete lue, puis un administrateur supprime le compte : 401, pas 500.
    from app.api.deps import get_current_user

    ghost = User(id=999_999, email="parti@example.com", password_hash="h")
    trader.app.dependency_overrides[get_current_user] = lambda: ghost  # type: ignore[attr-defined]
    assert error_code(trader.post(POSITIONS, json=SAFE_ORDER_BODY)) == (401, "unauthorized")


def test_le_double_clic_rend_le_meme_gain_que_la_liste(
    trader: TestClient, engine: Engine, feed: FakeFeed
) -> None:
    order = SAFE_ORDER_BODY | {"client_order_id": str(uuid4())}
    assert trader.post(POSITIONS, json=order).status_code == 201  # a 1 000
    set_asset_active(engine, BTC)
    feed.redis.delete(f"prices:last:{BTC}")
    candle(engine, BTC, close=990, hours_ago=1)
    assert trader.post(POSITIONS, json=order).json()["pnl"] == -10
    assert trader.get(POSITIONS).json()[0]["pnl"] == -10

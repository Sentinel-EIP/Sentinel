"""L'evaluation dans la reponse de `POST /risk/check` (docs/API.md, 5.8). Capital de
10 000, BTC a 1 000 ; bougies d'une heure de 990 a 1 010, donc un ATR de 20."""

import math
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session

from app.models import Candle
from app.models.base import as_utc
from app.services.evaluation import read_market
from app.services.market import read_candles, upsert_candles
from tests.gilet_outils import BTC, ETH, SAFE_ORDER_BODY, FakeFeed, seed_position

HOUR = timedelta(hours=1)
ORDER = SAFE_ORDER_BODY | {"target_price": 1_100}


def candles(
    engine: Engine, count: int = 31, late: int = 0, symbol: str = BTC, closes: Any = (1_000,)
) -> None:
    """`count` bougies closes, la derniere avec `late` heures de retard."""
    last = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - HOUR * (1 + late)
    with Session(engine) as s:
        rows = [
            Candle(
                symbol=symbol,
                timeframe="1h",
                ts=last - HOUR * i,
                open=closes[i % len(closes)],
                high=max(closes) + 10,
                low=min(closes) - 10,
                close=closes[i % len(closes)],
                volume=1,
            )
            for i in range(count)
        ]
        upsert_candles(s, rows)
        s.commit()


def check(client: TestClient, **changes: Any) -> dict[str, Any]:
    r = client.post("/risk/check", json=ORDER | changes)
    assert r.status_code == 200, r.text
    body: dict[str, Any] = r.json()
    return body


def codes(body: dict[str, Any]) -> tuple[list[str], list[str]]:
    return [p["code"] for p in body["pros"]], [p["code"] for p in body["cons"]]


def test_une_position_saine(trader: TestClient, engine: Engine) -> None:
    candles(engine)
    body = check(trader)
    # 0,5 % de risque pour une limite de 1 % : la moitie des 40 points, rien d'autre.
    assert body["risk_score"] == 20
    assert codes(body) == (
        ["risk_within_limit", "has_stop", "stop_outside_noise", "good_reward_risk"],
        [],
    )
    assert body["pros"][0]["message"] == "Risque de 0,5 % du capital, pour une limite de 1 %"
    assert (body["confidence"], body["reliability"]) == (None, None)
    assert body["model_version"] == "eval-0.1"
    # Le verdict du gilet reste a sa place.
    assert (body["decision"], body["amount_at_risk"], body["reward_risk_ratio"]) == ("ok", 50, 2)


def test_un_stop_trop_pres_du_prix(trader: TestClient, engine: Engine) -> None:
    candles(engine)
    assert "stop_inside_noise" in codes(check(trader, stop_price=981))[1]
    assert "stop_outside_noise" in codes(check(trader, stop_price=979))[0]


def test_un_marche_agite(trader: TestClient, engine: Engine) -> None:
    candles(engine, closes=(1_000, 1_020))  # 2 % par heure : bien plus de 80 % par an
    assert "high_volatility" in codes(check(trader))[1]


@pytest.mark.parametrize(
    ("count", "late", "scored"),
    [(0, 0, False), (30, 0, False), (31, 0, True), (31, 5, False)],
    ids=["aucune bougie", "trop peu", "assez", "perimees"],
)
def test_sans_donnees_suffisantes_pas_de_score(
    trader: TestClient, engine: Engine, count: int, late: int, scored: bool
) -> None:
    if count:
        candles(engine, count, late)
    body = check(trader)
    assert (body["risk_score"] is not None) is scored
    assert ("stop_outside_noise" in codes(body)[0]) is scored
    assert body["decision"] == "ok"  # le gilet, lui, repond toujours


def test_sans_stop(trader: TestClient, engine: Engine) -> None:
    candles(engine)
    body = check(trader, stop_price=None)
    assert body["risk_score"] == 40 + 25 + 20  # tout, sauf la volatilite d'un marche calme
    assert codes(body) == ([], ["risk_above_limit", "no_stop"])


@pytest.mark.parametrize(("missing", "used"), [(1.9, True), (2.1, False)])
def test_perimees_au_dela_de_deux_bougies_de_retard(
    engine: Engine, session: Session, missing: float, used: bool
) -> None:
    candles(engine)
    last = read_candles(session, BTC, "1h", 1)[0]
    now = as_utc(last.ts) + HOUR * (1 + missing)  # une bougie se ferme une heure apres
    assert (read_market(session, BTC, now) is not None) is used


def test_la_volatilite_est_annuelle_un_marche_ouvert_tous_les_jours(
    engine: Engine, session: Session
) -> None:
    candles(engine, count=101, closes=(1_000, 1_010))
    market = read_market(session, BTC, datetime.now(UTC))
    assert market is not None
    # 100 rendements de +-1 %, ramenes a 24 x 365 heures (et non 252 jours de bourse).
    hourly = math.log(1.01) * math.sqrt(100 / 99)
    assert market.volatility == pytest.approx(hourly * math.sqrt(24 * 365))


def test_la_volatilite_porte_sur_500_bougies(engine: Engine, session: Session) -> None:
    # 499 bougies calmes et un prix different a la 500e : il compte. A la 501e, il ne compte plus.
    candles(engine, count=499)
    candles(engine, count=1, late=499, closes=(1_100,))
    now = datetime.now(UTC)
    market = read_market(session, BTC, now)
    assert market is not None
    assert market.volatility > 0
    session.expire_all()
    candles(engine, count=500)
    candles(engine, count=1, late=500, closes=(1_100,))
    market = read_market(session, BTC, now)
    assert market is not None
    assert market.volatility == 0


def test_les_bougies_d_un_autre_actif_ne_comptent_pas(trader: TestClient, engine: Engine) -> None:
    candles(engine, symbol=ETH)
    assert check(trader)["risk_score"] is None


def test_la_limite_reglee_par_le_trader_sert_de_reference(
    trader: TestClient, engine: Engine
) -> None:
    candles(engine)
    trader.put("/risk/rules/max_risk_per_trade_pct", json={"value": 0.5, "mode": "warn"})
    assert check(trader)["risk_score"] == 40


@pytest.mark.parametrize(("loss", "near"), [(230, False), (240, True), (300, True)])
def test_perte_du_jour_proche_de_la_limite(
    trader: TestClient, engine: Engine, loss: float, near: bool
) -> None:
    # Limite de 3 % de 10 000, soit 300 : proche a partir de 240.
    seed_position(engine, entry_price=1_000, exit_price=1_000 - loss)
    assert ("near_daily_loss_limit" in codes(check(trader))[1]) is near


def test_l_evaluation_ne_bloque_rien(trader: TestClient, engine: Engine, feed: FakeFeed) -> None:
    # Un mauvais score n'est pas un refus : seul le gilet decide.
    candles(engine)
    body = check(trader, stop_price=999, target_price=1_000.5)
    assert set(codes(body)[1]) == {"stop_inside_noise", "poor_reward_risk"}
    assert body["decision"] == "ok"

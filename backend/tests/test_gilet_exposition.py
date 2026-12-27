"""Exposition totale : la valeur des positions ouvertes ne depasse pas la limite du
trader, 100 % de son capital par defaut (docs/API.md, 5.2). Capital de 10 000."""

from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.risk.check import Decision, PeriodState, PositionPlan, Side, check_new_position
from app.risk.limits import BOUNDS, DEFAULT_RULES, LimitKind, Mode, Rule
from tests.conftest import register
from tests.gilet_outils import BTC, ETH, FakeFeed, declare_capital, error_code, seed_position

KIND, POSITIONS = "max_total_exposure_pct", "/portfolio/positions"
NOW = datetime(2026, 12, 25, 18, 0, tzinfo=UTC)
CALM = PeriodState(day_trade_count=0, day_realized_pnl=0, unrealized_losses=0)


def order(quantity: float, **changes: object) -> dict[str, Any]:
    """Un achat de BTC a 1 000, stop colle au prix : presque aucun risque affiche."""
    return {"symbol": BTC, "side": "long", "quantity": quantity, "stop_price": 999.9} | changes


def kinds(client: TestClient, body: dict[str, Any]) -> list[str]:
    r = client.post("/risk/check", json=body)
    assert r.status_code == 200, r.text
    return [v["kind"] for v in r.json()["violations"]]


# --- La regle -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("quantity", "decision"), [(9.99, Decision.OK), (10, Decision.OK), (10.01, Decision.BLOCK)]
)
def test_on_ne_tient_pas_plus_que_son_capital(quantity: float, decision: Decision) -> None:
    result = check_new_position(
        PositionPlan(Side.LONG, quantity, 1_000, stop_price=999.9), DEFAULT_RULES, CALM, 10_000, NOW
    )
    assert result.decision is decision


@pytest.mark.parametrize("side", [Side.LONG, Side.SHORT])
def test_les_positions_deja_ouvertes_comptent(side: Side) -> None:
    # 6 000 deja ouverts : il reste 4 000.
    stop = 999.9 if side is Side.LONG else 1_000.1

    def decide(quantity: float) -> Decision:
        new = PositionPlan(side, quantity, 1_000, stop_price=stop)
        return check_new_position(
            new, DEFAULT_RULES, CALM, 10_000, NOW, open_positions_value=6_000
        ).decision

    assert (decide(4), decide(4.01)) == (Decision.OK, Decision.BLOCK)


def test_en_mode_avertir_le_trader_decide() -> None:
    rules = DEFAULT_RULES | {LimitKind.TOTAL_EXPOSURE: Rule(100, Mode.WARN)}
    new = PositionPlan(Side.LONG, 11, 1_000, stop_price=999.9)
    assert check_new_position(new, rules, CALM, 10_000, NOW).decision is Decision.WARN


@pytest.mark.parametrize(
    ("value", "accepted"), [(0, False), (10, True), (15, False), (200, True), (210, False)]
)
def test_reglable_de_10_a_200_par_pas_de_10(value: float, accepted: bool) -> None:
    assert BOUNDS[LimitKind.TOTAL_EXPOSURE].accepts(value) is accepted


def test_un_tres_grand_nombre_reste_lisible() -> None:
    # 2 000 BTC pour 10 000 de capital : jamais « 1,82469e+06 % ».
    huge = PositionPlan(Side.LONG, 2_000, 91_234.5, stop_price=91_234.49)
    [violation] = check_new_position(huge, DEFAULT_RULES, CALM, 10_000, NOW).violations
    assert violation.message == (
        "Avec cette position, vos positions ouvertes valent 1824690 % de votre capital, "
        "votre limite est 100 %."
    )


# --- Par l'API ----------------------------------------------------------------


def test_position_enorme_avec_un_stop_colle_au_prix_refusee(trader: TestClient) -> None:
    r = trader.post(POSITIONS, json=order(1_000) | {"acknowledge_warnings": True})
    assert error_code(r) == (409, "risk_blocked")
    [violation] = r.json()["error"]["details"]["violations"]
    assert (violation["kind"], violation["value"], violation["limit"]) == (KIND, 10_000, 100)
    # Aucune heure ne leve ce refus : il faut reduire la position.
    assert violation["unblocks_at"] is None
    assert trader.get(POSITIONS).json() == []


def test_plusieurs_positions_s_additionnent(trader: TestClient) -> None:
    assert trader.post(POSITIONS, json=order(6)).status_code == 201
    eth = {"symbol": ETH, "side": "short", "stop_price": 100.1}  # ETH a 100
    assert trader.post(POSITIONS, json=eth | {"quantity": 40.1}).status_code == 409
    assert trader.post(POSITIONS, json=eth | {"quantity": 40}).status_code == 201


def test_fermer_une_position_rend_la_place(trader: TestClient) -> None:
    pid = trader.post(POSITIONS, json=order(10)).json()["id"]
    assert kinds(trader, order(1)) == [KIND]
    trader.post(f"{POSITIONS}/{pid}/close")
    assert kinds(trader, order(1)) == []


def test_les_positions_ouvertes_comptent_au_prix_du_moment(
    trader: TestClient, engine: Engine, feed: FakeFeed
) -> None:
    # Achetees 5 000, elles en valent 9 000 : il reste 1 000, pas 5 000.
    seed_position(engine, quantity=50, symbol=ETH, entry_price=100, stop_price=95)
    feed.set_price(ETH, 180)
    assert (kinds(trader, order(1)), kinds(trader, order(1.1))) == ([], [KIND])


def test_une_hausse_du_prix_ne_ferme_ni_ne_bloque_la_sortie(
    trader: TestClient, feed: FakeFeed
) -> None:
    pid = trader.post(POSITIONS, json=order(10)).json()["id"]
    feed.set_price(BTC, 1_500)  # 150 % du capital
    assert [p["status"] for p in trader.get(POSITIONS).json()] == ["open"]
    assert trader.post(f"{POSITIONS}/{pid}/close").status_code == 200


def test_monter_la_limite_attend_minuit(trader: TestClient) -> None:
    r = trader.put(f"/risk/rules/{KIND}", json={"value": 200, "mode": "block"}).json()
    assert (r["value"], r["pending"]["value"]) == (100, 200)
    assert kinds(trader, order(15)) == [KIND]


def test_baisser_la_limite_est_immediat(trader: TestClient) -> None:
    r = trader.put(f"/risk/rules/{KIND}", json={"value": 50, "mode": "block"}).json()
    assert (r["value"], r["pending"], r["reached"], r["blocking"]) == (50, None, False, False)
    assert (kinds(trader, order(5)), kinds(trader, order(5.1))) == ([], [KIND])


def test_les_positions_d_alice_ne_comptent_pas_pour_bob(trader: TestClient, engine: Engine) -> None:
    trader.post(POSITIONS, json=order(10))
    register(trader, engine, "bob@example.com")
    declare_capital(trader)
    assert kinds(trader, order(10)) == []

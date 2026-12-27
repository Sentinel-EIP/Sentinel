"""Limites du trader, controle d'une position et journal (docs/API.md, 5.2, 5.3 et 5.5)."""

from datetime import UTC, datetime
from typing import Any

import fakeredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, select

from app.feed.latest import PriceReader, get_price_reader
from app.models import RiskRule
from app.risk.limits import next_midnight
from tests.gilet_outils import SAFE_ORDER_BODY, FakeFeed, error_code, seed_position, yesterday


def _rules(client: TestClient) -> dict[str, dict[str, Any]]:
    r = client.get("/risk/rules")
    assert r.status_code == 200, r.text
    return {rule["kind"]: rule for rule in r.json()}


def _change(client: TestClient, kind: str, value: float, mode: str) -> Any:
    return client.put(f"/risk/rules/{kind}", json={"value": value, "mode": mode})


# --- Les limites --------------------------------------------------------------


def test_limites_par_defaut_avant_meme_de_declarer_son_capital(
    client: TestClient, logged_in_as_alice: dict[str, str], feed: FakeFeed
) -> None:
    rules = _rules(client)
    assert {k: (r["value"], r["mode"]) for k, r in rules.items()} == {
        "max_risk_per_trade_pct": (1, "warn"),
        "max_daily_trades": (8, "block"),
        "max_daily_loss_pct": (3, "block"),
        "max_weekly_loss_pct": (6, "block"),
        "max_total_exposure_pct": (100, "block"),
        "require_stop": (0, "block"),
    }
    assert not any(r["reached"] or r["blocking"] or r["pending"] for r in rules.values())


def test_durcir_s_applique_tout_de_suite(trader: TestClient) -> None:
    assert _change(trader, "max_daily_trades", 5, "block").json()["value"] == 5
    assert _rules(trader)["max_daily_trades"]["value"] == 5


def test_assouplir_attend_minuit(trader: TestClient) -> None:
    changed = _change(trader, "max_daily_trades", 10, "block").json()
    assert changed["value"] == 8
    assert changed["pending"]["value"] == 10
    effective = datetime.fromisoformat(changed["pending"]["effective_at"])
    assert effective == next_midnight(datetime.now(UTC))
    assert _rules(trader)["max_daily_trades"]["pending"]["value"] == 10


def test_assouplir_ne_leve_pas_un_blocage_en_cours(trader: TestClient, engine: Engine) -> None:
    for _ in range(8):
        seed_position(engine, exit_price=1_000)
    _change(trader, "max_daily_trades", 30, "warn")
    r = trader.post("/portfolio/positions", json=SAFE_ORDER_BODY)
    assert error_code(r) == (409, "risk_blocked")


def test_l_assouplissement_s_applique_une_fois_minuit_passe(
    trader: TestClient, engine: Engine
) -> None:
    _change(trader, "max_daily_trades", 10, "warn")
    with Session(engine) as s:
        row = s.exec(select(RiskRule)).one()
        row.pending_effective_at = yesterday()
        s.commit()
    rule = _rules(trader)["max_daily_trades"]
    assert (rule["value"], rule["mode"], rule["pending"]) == (10, "warn", None)


def test_revenir_a_la_regle_en_vigueur_annule_l_attente(trader: TestClient) -> None:
    _change(trader, "max_daily_loss_pct", 5, "block")
    assert _change(trader, "max_daily_loss_pct", 3, "block").json()["pending"] is None


@pytest.mark.parametrize(
    ("kind", "value"),
    [
        ("max_risk_per_trade_pct", 5.5),
        ("max_risk_per_trade_pct", 0.7),  # pas de 0,5
        ("max_daily_trades", 0),
        ("max_daily_loss_pct", 11),
    ],
)
def test_seuil_hors_des_bornes_de_la_maquette(trader: TestClient, kind: str, value: float) -> None:
    r = _change(trader, kind, value, "block")
    assert error_code(r) == (422, "validation_error")
    assert r.json()["error"]["details"][0]["loc"] == ["body", "value"]


def test_limite_inconnue(trader: TestClient) -> None:
    assert error_code(_change(trader, "max_leverage", 1, "block")) == (422, "validation_error")


def test_limite_atteinte_l_etat_du_jour_le_dit(trader: TestClient, engine: Engine) -> None:
    seed_position(engine, exit_price=700)  # -3 %
    loss = _rules(trader)["max_daily_loss_pct"]
    assert (loss["reached"], loss["blocking"]) == (True, True)
    assert datetime.fromisoformat(loss["blocked_until"]) == next_midnight(datetime.now(UTC))
    assert _rules(trader)["max_daily_trades"]["reached"] is False


# --- Le controle --------------------------------------------------------------


def test_controle_n_ouvre_rien_et_n_ecrit_rien(trader: TestClient) -> None:
    r = trader.post("/risk/check", json=SAFE_ORDER_BODY | {"target_price": 1_100})
    assert r.status_code == 200, r.text
    check = r.json()
    assert (check["decision"], check["entry_price"], check["stop_issue"]) == ("ok", 1_000, None)
    assert check["amount_at_risk"] == pytest.approx(50)
    assert check["risk_pct"] == pytest.approx(0.5)
    assert check["reward_risk_ratio"] == pytest.approx(2)
    assert trader.get("/portfolio/positions").json() == []
    assert trader.get("/risk/checks").json() == []


def test_controle_sans_stop_avertit(trader: TestClient) -> None:
    check = trader.post("/risk/check", json=SAFE_ORDER_BODY | {"stop_price": None}).json()
    assert (check["decision"], check["stop_issue"]) == ("warn", "missing")
    assert check["amount_at_risk"] == pytest.approx(1_000)
    [violation] = check["violations"]
    assert (violation["kind"], violation["unblocks_at"]) == ("max_risk_per_trade_pct", None)


# --- Le journal ---------------------------------------------------------------


def test_le_journal_garde_les_refus_et_les_avertissements_acceptes(
    trader: TestClient, engine: Engine
) -> None:
    risky = SAFE_ORDER_BODY | {"stop_price": 800}
    trader.post("/portfolio/positions", json=risky)
    opened = trader.post("/portfolio/positions", json=risky | {"acknowledge_warnings": True})
    seed_position(engine, exit_price=600)
    trader.post("/portfolio/positions", json=SAFE_ORDER_BODY | {"acknowledge_warnings": True})

    blocked, accepted, refused = trader.get("/risk/checks").json()  # le plus recent d'abord
    assert (refused["decision"], refused["position_id"]) == ("warn", None)
    assert refused["acknowledged_warnings"] is False
    assert accepted["position_id"] == opened.json()["id"]
    assert accepted["acknowledged_warnings"] is True
    assert accepted["violations"][0]["kind"] == "max_risk_per_trade_pct"
    assert (blocked["decision"], blocked["position_id"]) == ("block", None)
    assert blocked["acknowledged_warnings"] is False  # un blocage ne s'accepte pas
    assert blocked["violations"][0]["unblocks_at"] is not None


def test_redis_en_panne_repond_503(trader: TestClient) -> None:
    server = fakeredis.FakeServer()
    server.connected = False
    trader.app.dependency_overrides[get_price_reader] = (  # type: ignore[attr-defined]
        lambda: PriceReader(fakeredis.FakeRedis(server=server))
    )
    assert error_code(trader.post("/risk/check", json=SAFE_ORDER_BODY)) == (
        503,
        "price_unavailable",
    )

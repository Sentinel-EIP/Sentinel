"""Eloigner ou retirer un stop repasse par le gilet ; le resserrer, jamais (#355 ;
docs/API.md, 5.4).

Une unite a 1 000, stop a 950 ; capital de 10 000, reglages par defaut (1 % par trade en
mode avertir = 100, 3 % de perte par jour en mode bloquer = 300)."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, select

from app.models import RiskCheck
from app.risk.limits import week_start
from tests.changer_stop_outils import (
    BLOCKED,
    INVALID,
    POSITIONS,
    WARNING,
    levels,
    request_level_change,
    set_rule,
    traces,
)
from tests.gilet_outils import BTC, SAFE_ORDER_BODY, FakeFeed, error_code, seed_position


@pytest.mark.parametrize(
    ("side", "way", "price"), [("long", 1, 1_200), ("short", -1, 800)], ids=["achat", "vente"]
)
def test_l_exemple_du_contrat(
    trader: TestClient, engine: Engine, feed: FakeFeed, side: str, way: int, price: float
) -> None:
    def stop(gap: float) -> float:
        return 1_000 + way * gap  # la vente est le miroir de l'achat

    pid = seed_position(engine, side=side, stop_price=stop(-50))
    feed.set_price(BTC, price)

    r = request_level_change(trader, pid, stop_price=stop(-150))
    assert error_code(r) == WARNING
    assert r.json()["error"]["details"]["amount_at_risk"] == 150
    r = request_level_change(trader, pid, stop_price=None)
    assert error_code(r) == WARNING
    assert r.json()["error"]["details"]["risk_pct"] == 10
    assert error_code(request_level_change(trader, pid, stop_price=stop(250))) == INVALID
    assert levels(trader, pid) == (stop(-50), None)  # aucun refus n'a change la position

    assert request_level_change(trader, pid, stop_price=stop(-80)).status_code == 200
    assert request_level_change(trader, pid, stop_price=stop(100)).status_code == 200
    assert levels(trader, pid) == (stop(100), None)
    assert traces(engine, pid) == [
        (stop(-50), stop(-80), None, None),
        (stop(-80), stop(100), None, None),
    ]


def test_un_avertissement_se_confirme(trader: TestClient, engine: Engine, feed: FakeFeed) -> None:
    pid = seed_position(engine, target_price=1_300)
    feed.set_price(BTC, 1_020)
    asked = datetime.now(UTC)
    r = request_level_change(trader, pid, stop_price=850)
    assert error_code(r) == WARNING
    error = r.json()["error"]
    assert error["message"] == "Changement au-dela de vos limites"
    details = error["details"]
    assert abs((datetime.fromisoformat(details.pop("price_ts")) - asked).total_seconds()) < 5
    assert details == {
        "decision": "warn",
        "entry_price": 1_000,  # le prix d'entree de la position, pas 1 020
        "amount_at_risk": 150,
        "risk_pct": 1.5,
        "reward_risk_ratio": 2,
        "stop_issue": None,
        "violations": [
            {
                "kind": "max_risk_per_trade_pct",
                "mode": "warn",
                "limit": 1,
                "value": 1.5,
                "unblocks_at": None,
                "message": "Cette position risque 1,5 % de votre capital, votre limite est 1 %.",
            }
        ],
    }
    r = request_level_change(trader, pid, stop_price=850, acknowledge_warnings=True)
    assert (r.status_code, r.json()["stop_price"]) == (200, 850)
    assert traces(engine, pid) == [(950, 850, 1_300, 1_300)]


def test_un_blocage_ne_se_confirme_pas(trader: TestClient, engine: Engine) -> None:
    set_rule(engine, "max_risk_per_trade_pct", 1)
    pid = seed_position(engine)
    r = request_level_change(trader, pid, stop_price=899, acknowledge_warnings=True)
    assert error_code(r) == BLOCKED
    assert r.json()["error"]["message"] == "Changement bloque par vos limites"
    assert request_level_change(trader, pid, stop_price=900).status_code == 200  # 1 %, pas au-dela
    # Deja au-dela de la limite, une position peut toujours se proteger mieux.
    risky = seed_position(engine, quantity=10, stop_price=800)
    assert request_level_change(trader, risky, stop_price=810).status_code == 200


@pytest.mark.parametrize("period", ["jour", "semaine"])
def test_pendant_un_blocage_on_se_protege_mais_on_ne_s_expose_pas(
    trader: TestClient, engine: Engine, feed: FakeFeed, period: str
) -> None:
    if period == "jour":
        seed_position(engine, exit_price=700)  # 300 de perte aujourd'hui
    else:
        set_rule(engine, "max_daily_loss_pct", 10)  # lance un lundi, la perte est aussi du jour
        monday = week_start(datetime.now(UTC))
        seed_position(engine, exit_price=400, opened_at=monday, closed_at=monday)
    kind = {"jour": "max_daily_loss_pct", "semaine": "max_weekly_loss_pct"}[period]
    pid = seed_position(engine, target_price=1_300)
    bare = seed_position(engine, stop_price=None)
    feed.set_price(BTC, 1_200)

    for stop in (949, None):
        r = request_level_change(trader, pid, stop_price=stop, acknowledge_warnings=True)
        assert error_code(r) == BLOCKED
        violations = r.json()["error"]["details"]["violations"]
        assert kind in [v["kind"] for v in violations]
    assert levels(trader, pid) == (950, 1_300)

    assert request_level_change(trader, pid, stop_price=960).status_code == 200
    assert request_level_change(trader, pid, stop_price=1_100).status_code == 200  # dans le gain
    assert (
        error_code(request_level_change(trader, pid, stop_price=1_050)) == BLOCKED
    )  # et on y reste
    assert request_level_change(trader, pid, target_price=1_250).status_code == 200
    assert request_level_change(trader, pid, target_price=None).status_code == 200
    assert request_level_change(trader, bare, stop_price=1).status_code == 200


def test_la_perte_constatee_bloque_meme_si_le_prix_remonte(
    trader: TestClient, engine: Engine, feed: FakeFeed
) -> None:
    pid = seed_position(engine, quantity=4, stop_price=910)
    feed.set_price(BTC, 920)  # 320 de perte latente : la limite du jour est touchee
    assert (
        error_code(request_level_change(trader, pid, stop_price=905, acknowledge_warnings=True))
        == BLOCKED
    )
    feed.set_price(BTC, 1_100)
    assert (
        error_code(request_level_change(trader, pid, stop_price=905, acknowledge_warnings=True))
        == BLOCKED
    )
    assert error_code(trader.post(POSITIONS, json=SAFE_ORDER_BODY)) == BLOCKED


@pytest.mark.parametrize("new_stop", [910, None])
def test_un_stop_deja_touche_ne_s_eloigne_plus(
    trader: TestClient, engine: Engine, feed: FakeFeed, new_stop: float | None
) -> None:
    """Stop a 950, prix a 945 : la position se ferme dans la seconde. Eloigner son stop a ce
    moment-la, ce serait l'ignorer."""
    pid = seed_position(engine, target_price=1_300)
    feed.set_price(BTC, 945)
    r = request_level_change(trader, pid, stop_price=new_stop, acknowledge_warnings=True)
    assert error_code(r) == (409, "conflict")
    assert request_level_change(trader, pid, target_price=1_200).status_code == 200
    assert levels(trader, pid) == (950, 1_200)
    feed.set_price(BTC, 951)  # pas touche : c'est au gilet de juger
    assert (
        request_level_change(
            trader, pid, stop_price=new_stop, acknowledge_warnings=True
        ).status_code
        == 200
    )


def test_remplacer_un_stop_ignore_pendant_un_blocage(trader: TestClient, engine: Engine) -> None:
    """Un stop ignore ne protege de rien : en mettre un vrai, c'est se proteger."""
    seed_position(engine, exit_price=700)  # limite du jour atteinte
    pid = seed_position(engine, stop_price=1_100)  # au-dessus du prix d'achat : ignore
    assert request_level_change(trader, pid, stop_price=950).status_code == 200


def test_le_stop_obligatoire_ne_se_retire_pas(trader: TestClient, engine: Engine) -> None:
    pid = seed_position(engine, quantity=0.05)  # 50 en jeu sans stop : sous la limite de risque
    set_rule(engine, "require_stop", 1)
    r = request_level_change(trader, pid, stop_price=None, acknowledge_warnings=True)
    assert error_code(r) == BLOCKED
    [violation] = r.json()["error"]["details"]["violations"]
    assert violation["kind"] == "require_stop"
    assert request_level_change(trader, pid, stop_price=900).status_code == 200


def test_sans_stop_obligatoire_une_petite_position_peut_s_en_passer(
    trader: TestClient, engine: Engine
) -> None:
    pid = seed_position(engine, quantity=0.05)
    assert request_level_change(trader, pid, stop_price=None).json()["stop_price"] is None


def test_ce_n_est_pas_un_nouveau_trade(trader: TestClient, engine: Engine) -> None:
    pid = seed_position(engine)
    for _ in range(8):
        seed_position(engine, quantity=2)  # 9 trades sur 8, 170 % du capital expose
    assert error_code(trader.post(POSITIONS, json=SAFE_ORDER_BODY)) == BLOCKED
    assert request_level_change(trader, pid, stop_price=920).status_code == 200


def test_le_journal_ne_garde_que_les_ouvertures(trader: TestClient, engine: Engine) -> None:
    pid = seed_position(engine)
    request_level_change(trader, pid, stop_price=800)
    request_level_change(trader, pid, stop_price=800, acknowledge_warnings=True)
    assert trader.get("/risk/checks").json() == []
    with Session(engine) as s:
        assert s.exec(select(RiskCheck)).all() == []

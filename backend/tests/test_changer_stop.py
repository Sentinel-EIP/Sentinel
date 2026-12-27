"""Changer le stop ou l'objectif d'une position ouverte, par l'API (#355 ; docs/API.md, 5.4).

Une unite a 1 000, stop a 950. Ce que le gilet refuse est dans test_changer_stop_gilet."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, select

from app.main import app
from app.models import Asset
from tests.changer_stop_outils import (
    BLOCKED,
    INVALID,
    NO_PRICE,
    POSITIONS,
    WARNING,
    levels,
    request_level_change,
    traces,
)
from tests.conftest import register
from tests.gilet_outils import BTC, ETH, FakeFeed, declare_capital, error_code, seed_position

# --- Absent, null, identique --------------------------------------------------


def test_un_champ_absent_ne_change_pas_et_null_retire(trader: TestClient, engine: Engine) -> None:
    pid = seed_position(engine, target_price=1_300)
    r = request_level_change(trader, pid, target_price=1_200)
    assert r.status_code == 200
    assert r.json() == trader.get(POSITIONS).json()[0]  # meme format que la liste
    assert (r.json()["stop_price"], r.json()["target_price"]) == (950, 1_200)
    assert r.json()["current_price"] == 1_000
    assert request_level_change(trader, pid, target_price=None).json()["target_price"] is None
    assert request_level_change(trader, pid, stop_price=960, target_price=1_100).status_code == 200
    assert traces(engine, pid) == [
        (950, 950, 1_300, 1_200),
        (950, 950, 1_200, None),
        (950, 960, None, 1_100),
    ]


def test_une_valeur_deja_en_place_ne_laisse_pas_de_trace(
    trader: TestClient, engine: Engine, feed: FakeFeed
) -> None:
    pid = seed_position(engine, stop_price=None, target_price=1_300)
    # La base arrondit (8 decimales, 15 chiffres) : la meme valeur n'est pas un changement.
    big = 123_456_789.12345679
    assert (
        request_level_change(trader, pid, stop_price=950.123456785, target_price=big).status_code
        == 200
    )
    feed.go_offline()  # rien ne change : aucun prix n'est necessaire
    assert request_level_change(trader, pid, stop_price=950.123456785).status_code == 200
    assert (
        request_level_change(trader, pid, stop_price=950.12345679, target_price=big).status_code
        == 200
    )
    assert len(traces(engine, pid)) == 1
    assert levels(trader, pid)[0] == pytest.approx(950.123456785, abs=6e-9)


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"acknowledge_warnings": True},  # aucun niveau
        {"stop": 960},
        {"stop_price": 960, "taget_price": 1_100},  # tout est refuse, le bon champ aussi
        {"stop_price": 0},
        {"stop_price": -1},
        {"target_price": 1e10},
        {"stop_price": "bas"},
        {"stop_price": 960, "acknowledge_warnings": None},
    ],
)
def test_une_demande_mal_formee_ne_change_rien(
    trader: TestClient, engine: Engine, body: dict[str, Any]
) -> None:
    pid = seed_position(engine)
    assert error_code(request_level_change(trader, pid, **body)) == INVALID
    assert levels(trader, pid) == (950, None)


# --- Un nouveau niveau se compare au prix du moment ---------------------------


@pytest.mark.parametrize("gap", [0, 0.000000004], ids=["egal", "egal une fois arrondi"])
@pytest.mark.parametrize(
    ("side", "field"),
    [
        ("long", "stop_price"),
        ("long", "target_price"),
        ("short", "stop_price"),
        ("short", "target_price"),
    ],
)
def test_un_niveau_deja_atteint_est_refuse(
    trader: TestClient, engine: Engine, feed: FakeFeed, side: str, field: str, gap: float
) -> None:
    pid = seed_position(engine, side=side, stop_price=None)
    feed.set_price(BTC, 1_100)
    below = (side == "long") is (field == "stop_price")  # ou ce niveau doit etre
    away = -1 if below else 1
    for level in (1_100 + away * gap, 1_100 - away * 50):
        r = request_level_change(trader, pid, **{field: level})
        assert error_code(r) == INVALID
        [detail] = r.json()["error"]["details"]
        assert (detail["loc"], detail["type"]) == (["body", field], "out_of_bounds")
        assert detail["message"] == (
            "Deja atteint au prix du moment (1100) : la position se fermerait aussitot"
        )
    assert request_level_change(trader, pid, **{field: 1_100 + away * 0.01}).status_code == 200
    assert len(traces(engine, pid)) == 1


def test_un_vieux_niveau_mal_place_n_empeche_pas_de_resserrer(
    trader: TestClient, engine: Engine
) -> None:
    # Objectif sous le prix depuis l'ouverture : ignore. Le trader n'y touche pas.
    pid = seed_position(engine, target_price=900)
    assert request_level_change(trader, pid, stop_price=980).status_code == 200
    assert levels(trader, pid) == (980, 900)


def test_un_stop_ignore_ne_reduit_pas_le_montant_en_jeu(
    trader: TestClient, engine: Engine, feed: FakeFeed
) -> None:
    def at_stake() -> float:
        return float(trader.get("/portfolio/account").json()["at_stake"])

    pid = seed_position(engine, stop_price=1_100)
    feed.set_price(BTC, 1_200)
    assert at_stake() == 1_200  # rien ne fermera a 1 100 : toute la position
    assert request_level_change(trader, pid, stop_price=1_100).status_code == 200
    assert at_stake() == 100


def test_retirer_un_stop_ignore(trader: TestClient, engine: Engine) -> None:
    pid = seed_position(engine, stop_price=1_100)
    assert request_level_change(trader, pid, stop_price=None).status_code == 200
    assert levels(trader, pid) == (None, None)
    assert traces(engine, pid) == [(1_100, None, None, None)]


def test_tout_ou_rien(trader: TestClient, engine: Engine) -> None:
    pid = seed_position(engine, target_price=1_300)
    # Stop accepte, objectif deja atteint ; puis objectif accepte, stop trop loin.
    assert (
        error_code(request_level_change(trader, pid, stop_price=960, target_price=990)) == INVALID
    )
    assert (
        error_code(request_level_change(trader, pid, stop_price=800, target_price=1_200)) == WARNING
    )
    assert levels(trader, pid) == (950, 1_300)
    assert traces(engine, pid) == []


# --- Quelle position, avec quel prix ------------------------------------------


def test_la_position_d_un_autre_est_inconnue(trader: TestClient, engine: Engine) -> None:
    pid = seed_position(engine)
    register(trader, engine, "bob@example.com")  # connecte bob
    declare_capital(trader)
    r = request_level_change(trader, pid, stop_price=960)
    assert error_code(r) == (404, "not_found")
    assert (
        r.json() == request_level_change(trader, pid + 1, stop_price=960).json()
    )  # rien ne la trahit
    assert error_code(request_level_change(trader, 2**31, stop_price=960)) == INVALID
    assert traces(engine, pid) == []


def test_une_position_fermee_ne_change_plus(trader: TestClient, engine: Engine) -> None:
    pid = seed_position(engine, exit_price=1_000)
    assert error_code(request_level_change(trader, pid, stop_price=960)) == (409, "conflict")
    assert error_code(request_level_change(trader, pid, stop_price=950)) == (409, "conflict")
    assert traces(engine, pid) == []


def test_flux_coupe(trader: TestClient, engine: Engine, feed: FakeFeed) -> None:
    pid = seed_position(engine, target_price=1_300)
    feed.go_offline()
    assert error_code(request_level_change(trader, pid, stop_price=960)) == NO_PRICE
    assert (
        error_code(request_level_change(trader, pid, stop_price=None)) == NO_PRICE
    )  # le controle en veut un
    assert levels(trader, pid) == (950, 1_300)
    assert request_level_change(trader, pid, target_price=None).status_code == 200


def test_eloigner_son_stop_compte_la_perte_des_autres_positions(
    trader: TestClient, engine: Engine, feed: FakeFeed
) -> None:
    pid = seed_position(engine)
    seed_position(engine, symbol=ETH, quantity=30, entry_price=100, stop_price=80)
    feed.set_price(ETH, 90, age=120)  # prix perime : la perte du jour est inconnue
    assert (
        request_level_change(trader, pid, stop_price=960).status_code == 200
    )  # resserrer n'en depend pas
    r = request_level_change(trader, pid, stop_price=940)
    assert error_code(r) == NO_PRICE
    assert ETH in r.json()["error"]["message"]
    feed.set_price(ETH, 90.01)  # 299,70 de perte latente, pour une limite de 300
    assert request_level_change(trader, pid, stop_price=940).status_code == 200
    feed.set_price(ETH, 90)
    assert error_code(request_level_change(trader, pid, stop_price=930)) == BLOCKED


def test_un_actif_retire_garde_son_dernier_prix(
    trader: TestClient, engine: Engine, feed: FakeFeed
) -> None:
    pid = seed_position(engine, symbol=ETH, quantity=10, entry_price=100, stop_price=90)
    with Session(engine) as s:
        s.exec(select(Asset).where(Asset.symbol == ETH)).one().is_active = False
        s.commit()
    feed.set_price(ETH, 95, age=3_600)
    assert error_code(request_level_change(trader, pid, stop_price=96)) == INVALID
    assert request_level_change(trader, pid, stop_price=94).status_code == 200
    assert request_level_change(trader, pid, stop_price=92).status_code == 200


def test_les_exemples_de_la_page_de_l_api(
    trader: TestClient, engine: Engine, feed: FakeFeed
) -> None:
    feed.set_price(BTC, 49_800)
    pid = seed_position(engine, quantity=0.01, entry_price=49_800, stop_price=None)
    route = app.openapi()["paths"][POSITIONS + "/{position_id}"]["patch"]
    examples = route["requestBody"]["content"]["application/json"]["examples"]
    # Lus dans la page elle-meme : FastAPI en enleve les null.
    assert [e["value"] for e in examples.values()] == [
        {"target_price": 1_000_000},  # pre-rempli par Swagger : marche tel quel
        {"stop_price": 45_000},
        {"stop_price": 10_000, "acknowledge_warnings": True},
    ]
    for example in examples.values():
        assert request_level_change(trader, pid, **example["value"]).status_code == 200
    refused = request_level_change(
        trader, pid, stop_price=9_000
    )  # sans la confirmation, c'est un avertissement
    assert error_code(refused) == WARNING

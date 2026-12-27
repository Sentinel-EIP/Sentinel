"""Une demande envoyee deux fois n'ouvre qu'une position (#356, docs/API.md, 5.4) : double
clic, navigateur qui renvoie la demande apres une coupure, avertissement confirme."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import sleep
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.api import examples
from app.models import Position
from app.risk.check import CheckResult, check_new_position
from app.services import gilet
from tests.changer_stop_outils import request_level_change
from tests.conftest import TEST_DATABASE_URL, register
from tests.gilet_outils import (
    BTC,
    ETH,
    SAFE_ORDER_BODY,
    FakeFeed,
    declare_capital,
    error_code,
    seed_position,
)

POSITIONS = "/portfolio/positions"
ID = "c7f1e2a4-0b6d-4a8e-9d55-3f2b1c9e7a10"
# 1 unite a 1 000, stop a 800 : 2 % du capital, au-dessus de la limite de 1 % (avertir).
RISKY_ORDER_BODY = SAFE_ORDER_BODY | {"stop_price": 800}


def click(
    client: TestClient, order: dict[str, Any] = SAFE_ORDER_BODY, **changes: object
) -> Response:
    """Un clic sur « ouvrir », toujours avec le meme identifiant."""
    response: Response = client.post(POSITIONS, json=order | {"client_order_id": ID} | changes)
    return response


def all_position_ids(client: TestClient) -> list[int]:
    return [p["id"] for p in client.get(POSITIONS).json()]


# --- La meme demande ----------------------------------------------------------


def test_deux_clics_une_position(trader: TestClient) -> None:
    first, second = click(trader), click(trader)
    assert (first.status_code, second.status_code) == (201, 201)
    assert second.json() == first.json()
    assert all_position_ids(trader) == [first.json()["id"]]
    # Un seul trade compte, un seul controle au journal.
    assert trader.get("/portfolio/account").json()["today"]["trades"] == 1
    assert len(trader.get("/risk/checks").json()) == 1


def test_l_exemple_de_la_page_de_l_api(trader: TestClient) -> None:
    example = examples.POSITIONS["double_clic"]["value"]
    first, second = (trader.post(POSITIONS, json=example) for _ in range(2))
    assert (first.status_code, second.status_code) == (201, 201)
    assert all_position_ids(trader) == [first.json()["id"]] == [second.json()["id"]]


def test_le_prix_a_bouge_entre_les_deux_clics(trader: TestClient, feed: FakeFeed) -> None:
    click(trader)
    feed.set_price(BTC, 1_100)
    second = click(trader).json()
    # La position d'origine, a son prix d'origine : pas une seconde ouverte a 1 100.
    assert (second["entry_price"], second["current_price"], second["pnl"]) == (1_000, 1_100, 100)


def test_le_second_clic_ne_repasse_pas_par_le_gilet(trader: TestClient, engine: Engine) -> None:
    pid = click(trader).json()["id"]
    seed_position(
        engine, exit_price=600
    )  # -400 : la limite du jour est atteinte entre les deux clics
    assert error_code(trader.post(POSITIONS, json=SAFE_ORDER_BODY)) == (409, "risk_blocked")
    second = click(trader)
    assert (second.status_code, second.json()["id"]) == (201, pid)
    assert len(trader.get("/risk/checks").json()) == 2  # l'ouverture et le refus, rien de plus


def test_le_flux_se_coupe_entre_les_deux_clics(trader: TestClient, feed: FakeFeed) -> None:
    pid = click(trader).json()["id"]
    feed.redis.flushall()  # plus aucun prix, meme ancien
    second = click(trader)
    assert (second.status_code, second.json()["id"]) == (201, pid)
    assert second.json()["current_price"] is None


def test_une_position_fermee_entre_temps_ne_se_rouvre_pas(trader: TestClient) -> None:
    pid = click(trader).json()["id"]
    trader.post(f"{POSITIONS}/{pid}/close")
    second = click(trader)
    assert (second.status_code, second.json()["id"]) == (201, pid)
    assert (second.json()["status"], second.json()["close_reason"]) == ("closed", "manual")
    assert all_position_ids(trader) == [pid]


def test_un_stop_change_entre_temps_ne_compte_pas(trader: TestClient) -> None:
    # La demande est comparee a celle d'origine, pas a la position d'aujourd'hui.
    pid = click(trader).json()["id"]
    assert request_level_change(trader, pid, stop_price=990).status_code == 200
    second = click(trader)
    assert (second.status_code, second.json()["stop_price"]) == (201, 990)
    # Demander maintenant le stop d'aujourd'hui, c'est une autre demande.
    assert error_code(click(trader, stop_price=990)) == (422, "validation_error")


@pytest.mark.parametrize("quantity", [0.123456785, 0.1234567891, 0.00000001, 0.3])
def test_plus_de_decimales_que_la_base_n_en_garde(trader: TestClient, quantity: float) -> None:
    # La base garde 8 decimales, et 15 chiffres au plus : la demande renvoyee a l'identique
    # reste la meme.
    big = 123_456_789.12345679
    order = SAFE_ORDER_BODY | {
        "quantity": quantity,
        "stop_price": 950.123456785,
        "target_price": big,
    }
    first, second = click(trader, order), click(trader, order)
    assert (first.status_code, second.status_code) == (201, 201), second.text
    assert first.json()["id"] == second.json()["id"]


@pytest.mark.parametrize("written", [ID.upper(), ID.replace("-", ""), f"urn:uuid:{ID}"])
def test_le_meme_identifiant_ecrit_autrement(trader: TestClient, written: str) -> None:
    pid = click(trader).json()["id"]
    assert click(trader, client_order_id=written).json()["id"] == pid


# --- Deux demandes differentes ------------------------------------------------


@pytest.mark.parametrize("ids", [(str(uuid4()), str(uuid4())), (None, None), (ID, None)])
def test_sans_identifiant_commun_deux_positions(
    trader: TestClient, ids: tuple[str | None, str | None]
) -> None:
    pids = {click(trader, client_order_id=i).json()["id"] for i in ids}
    assert len(pids) == 2


def test_sans_le_champ_rien_ne_change(trader: TestClient) -> None:
    pids = {trader.post(POSITIONS, json=SAFE_ORDER_BODY).json()["id"] for _ in range(2)}
    assert len(pids) == 2


@pytest.mark.parametrize(
    "changes",
    [
        {"symbol": ETH, "stop_price": 95},
        {"side": "short"},
        {"quantity": 2},
        {"quantity": 1.00000001},  # une unite de la 8e decimale
        {"stop_price": 940},
        {"stop_price": None},
        {"target_price": 1_200},
        {"target_price": None},
    ],
    ids=str,
)
def test_le_meme_identifiant_pour_autre_chose_est_refuse(
    trader: TestClient, changes: dict[str, object]
) -> None:
    order = SAFE_ORDER_BODY | {"target_price": 1_100}
    pid = click(trader, order).json()["id"]
    r = click(trader, order, **changes)
    assert error_code(r) == (422, "validation_error")
    assert r.json()["error"]["details"][0]["loc"] == ["body", "client_order_id"]
    assert all_position_ids(trader) == [pid]
    assert len(trader.get("/risk/checks").json()) == 1


def test_deux_traders_peuvent_choisir_le_meme(trader: TestClient, engine: Engine) -> None:
    alice = click(trader).json()["id"]
    register(trader, engine, "bob@example.com")
    declare_capital(trader)
    bob = click(trader)
    assert bob.status_code == 201
    assert bob.json()["id"] != alice
    assert all_position_ids(trader) == [bob.json()["id"]]
    assert click(trader).json()["id"] == bob.json()["id"]


@pytest.mark.parametrize("wrong", ["", "abc", 12, ID + "0", [ID]])
def test_un_identifiant_illisible_est_refuse(trader: TestClient, wrong: object) -> None:
    assert error_code(click(trader, client_order_id=wrong)) == (422, "validation_error")
    assert all_position_ids(trader) == []


# --- Un refus ne consomme pas l'identifiant -----------------------------------


def test_confirmer_un_avertissement_avec_le_meme_identifiant(trader: TestClient) -> None:
    assert error_code(click(trader, RISKY_ORDER_BODY)) == (409, "risk_warning")
    confirmed = click(trader, RISKY_ORDER_BODY, acknowledge_warnings=True)
    assert confirmed.status_code == 201
    # Un clic de trop, confirme ou non : la meme position.
    for acknowledged in (True, False):
        again = click(trader, RISKY_ORDER_BODY, acknowledge_warnings=acknowledged)
        assert (again.status_code, again.json()["id"]) == (201, confirmed.json()["id"])
    assert len(all_position_ids(trader)) == 1


def test_changer_la_demande_apres_un_refus(trader: TestClient) -> None:
    # Rien n'est ouvert : le trader corrige son stop dans le meme formulaire.
    assert click(trader, RISKY_ORDER_BODY).status_code == 409
    fixed = click(trader)
    assert (fixed.status_code, fixed.json()["stop_price"]) == (201, 950)


def test_reessayer_quand_les_prix_reviennent(trader: TestClient, feed: FakeFeed) -> None:
    feed.go_offline()
    assert error_code(click(trader)) == (503, "price_unavailable")
    feed.go_online()
    assert click(trader).status_code == 201


# --- La base, et les clics vraiment simultanes --------------------------------


def test_la_base_refuse_deux_positions_pour_une_demande(trader: TestClient, engine: Engine) -> None:
    seed_position(engine, client_order_id=UUID(ID))
    with pytest.raises(IntegrityError):
        seed_position(engine, client_order_id=UUID(ID))


def together(clicks: int, call: Callable[[], Response]) -> list[Response]:
    start = Barrier(clicks)

    def one(_: int) -> Response:
        start.wait(timeout=10)
        return call()

    with ThreadPoolExecutor(clicks) as pool:
        return list(pool.map(one, range(clicks)))


@pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL absent")
@pytest.mark.parametrize("already", [0, 7], ids=["journee calme", "dernier trade du jour"])
def test_six_clics_au_meme_instant(
    trader: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch, already: int
) -> None:
    """Le controle dure : sans le verrou, les six auraient cherche avant la premiere ouverture."""

    def slow(*args: Any) -> CheckResult:
        sleep(0.1)
        return check_new_position(*args)

    monkeypatch.setattr(gilet, "check_new_position", slow)
    for _ in range(already):  # 7 trades sur 8 : la position ouverte atteint la limite
        seed_position(engine, exit_price=1_000)
    answers = together(6, lambda: click(trader))
    assert [r.status_code for r in answers] == [201] * 6
    assert len({r.json()["id"] for r in answers}) == 1
    with Session(engine) as s:
        assert len(s.exec(select(Position).where(Position.status == "open")).all()) == 1
    assert len(trader.get("/risk/checks").json()) == 1

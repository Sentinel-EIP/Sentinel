"""Fermeture automatique au stop et a l'objectif, de la base a l'API (#349)."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session

from app.feed import position_watch
from app.feed.latest import PriceReader
from app.models import Position
from app.services import auto_close
from tests.conftest import TEST_DATABASE_URL, register
from tests.gilet_outils import (
    BTC,
    ETH,
    SAFE_ORDER_BODY,
    FakeFeed,
    declare_capital,
    error_code,
    seed_position,
    set_asset_active,
)

POSITIONS = "/portfolio/positions"
Pass = Callable[[], int]


@pytest.fixture
def auto_close_pass(engine: Engine, feed: FakeFeed) -> Pass:
    """Un passage de la surveillance, comme le service feed chaque seconde."""

    def run() -> int:
        with Session(engine) as s:
            return auto_close.close_triggered_positions(s, PriceReader(feed.redis))

    return run


def read(engine: Engine, position_id: int) -> Position:
    with Session(engine) as s:
        position = s.get(Position, position_id)
        assert position is not None
        return position


def test_le_stop_ferme_au_prix_du_moment(
    trader: TestClient, feed: FakeFeed, auto_close_pass: Pass
) -> None:
    pid = trader.post(POSITIONS, json=SAFE_ORDER_BODY).json()["id"]  # 1 unite a 1 000, stop a 950
    feed.set_price(BTC, 950.01)
    assert auto_close_pass() == 0
    feed.set_price(BTC, 940)  # le prix saute par-dessus le stop
    assert auto_close_pass() == 1
    [closed] = trader.get(POSITIONS).json()
    assert (closed["id"], closed["status"], closed["close_reason"]) == (pid, "closed", "stop_loss")
    assert (closed["exit_price"], closed["pnl"]) == (940, -60)
    assert auto_close_pass() == 0  # une seule fermeture


def test_l_objectif_ferme_avec_le_gain(
    trader: TestClient, feed: FakeFeed, auto_close_pass: Pass
) -> None:
    trader.post(POSITIONS, json=SAFE_ORDER_BODY | {"target_price": 1_100})
    feed.set_price(BTC, 1_100)
    assert auto_close_pass() == 1
    [closed] = trader.get(POSITIONS).json()
    assert (closed["close_reason"], closed["pnl"]) == ("take_profit", 100)


def test_une_vente_se_ferme_quand_le_prix_monte(
    trader: TestClient, engine: Engine, feed: FakeFeed, auto_close_pass: Pass
) -> None:
    pid = seed_position(engine, side="short", stop_price=1_050, target_price=900)
    feed.set_price(BTC, 1_050)
    assert auto_close_pass() == 1
    assert read(engine, pid).close_reason == "stop_loss"


def test_fermer_a_la_main_apres_coup_repond_409(
    trader: TestClient, engine: Engine, feed: FakeFeed, auto_close_pass: Pass
) -> None:
    pid = seed_position(engine)
    feed.set_price(BTC, 900)
    auto_close_pass()
    assert trader.post(f"{POSITIONS}/{pid}/close").status_code == 409


def test_la_perte_du_stop_bloque_jusqu_a_minuit(
    trader: TestClient, engine: Engine, feed: FakeFeed, auto_close_pass: Pass
) -> None:
    # Capital 10 000, limite de perte 3 % = 300. Le stop fait perdre 400.
    seed_position(engine, quantity=4, stop_price=900)
    feed.set_price(BTC, 900)
    assert auto_close_pass() == 1
    feed.set_price(BTC, 1_000)  # le prix remonte : trop tard, la perte est prise
    assert error_code(trader.post(POSITIONS, json=SAFE_ORDER_BODY)) == (409, "risk_blocked")


@pytest.mark.parametrize("winner_first", [False, True])
def test_un_gain_ferme_au_meme_prix_n_efface_pas_la_limite_touchee(
    trader: TestClient, engine: Engine, feed: FakeFeed, auto_close_pass: Pass, winner_first: bool
) -> None:
    """A 1 040, une vente perd 320 (limite 300) et un achat gagne 400. Le gain d'une position
    n'efface pas la perte d'une autre (5.1) : bloque, quelle que soit la plus ancienne."""
    loser = {"side": "short", "quantity": 8, "stop_price": 1_040}
    winner = {"quantity": 10, "stop_price": None, "target_price": 1_040}
    for position in (winner, loser) if winner_first else (loser, winner):
        seed_position(engine, **position)
    feed.set_price(BTC, 1_040)
    assert auto_close_pass() == 2
    assert error_code(trader.post(POSITIONS, json=SAFE_ORDER_BODY)) == (409, "risk_blocked")


def test_un_actif_retire_ne_se_ferme_pas_tout_seul(
    trader: TestClient, engine: Engine, feed: FakeFeed, auto_close_pass: Pass
) -> None:
    pid = seed_position(engine)
    set_asset_active(engine, BTC)
    feed.set_price(BTC, 900, age=30)  # son dernier prix est encore recent
    assert auto_close_pass() == 0
    assert read(engine, pid).status == "open"
    assert trader.post(f"{POSITIONS}/{pid}/close").status_code == 200  # au trader de fermer


@pytest.mark.parametrize("cut", ["flux coupe", "prix vieux de deux minutes"])
def test_rien_ne_se_ferme_sur_un_prix_perime(
    trader: TestClient, engine: Engine, feed: FakeFeed, auto_close_pass: Pass, cut: str
) -> None:
    pid = seed_position(engine)
    feed.set_price(BTC, 900, age=0 if cut == "flux coupe" else 120)
    if cut == "flux coupe":
        feed.go_offline()
    assert auto_close_pass() == 0
    feed.go_online()  # les prix reviennent, toujours sous le stop
    feed.set_price(BTC, 890)
    assert auto_close_pass() == 1
    assert read(engine, pid).exit_price == 890


def test_un_actif_sans_prix_ne_retient_pas_les_autres(
    trader: TestClient, engine: Engine, feed: FakeFeed, auto_close_pass: Pass
) -> None:
    stuck = seed_position(engine, symbol="LUNAUSDC")
    pid = seed_position(engine)
    feed.set_price(BTC, 900)
    assert auto_close_pass() == 1
    assert [read(engine, i).status for i in (stuck, pid)] == ["open", "closed"]


def test_une_position_reelle_reste_au_courtier(
    trader: TestClient, engine: Engine, feed: FakeFeed, auto_close_pass: Pass
) -> None:
    pid = seed_position(engine, mode="real")
    feed.set_price(BTC, 900)
    assert auto_close_pass() == 0
    assert read(engine, pid).status == "open"


def test_sans_stop_la_position_reste_ouverte(
    trader: TestClient, engine: Engine, feed: FakeFeed, auto_close_pass: Pass
) -> None:
    seed_position(engine, stop_price=None)
    feed.set_price(BTC, 1)
    assert auto_close_pass() == 0


def test_chaque_trader_garde_sa_perte(
    trader: TestClient, engine: Engine, feed: FakeFeed, auto_close_pass: Pass
) -> None:
    seed_position(engine, quantity=4, stop_price=900)  # alice perd 400
    register(trader, engine, "bob@example.com")  # connecte bob
    declare_capital(trader)
    bob = seed_position(engine, "bob@example.com", symbol=ETH, entry_price=100, stop_price=90)
    feed.set_price(BTC, 900)
    assert auto_close_pass() == 1
    assert read(engine, bob).status == "open"
    assert trader.get("/portfolio/account").json()["today"]["loss_pct"] == 0


def test_un_echec_ne_retient_pas_les_autres(
    trader: TestClient,
    engine: Engine,
    feed: FakeFeed,
    auto_close_pass: Pass,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first, second = seed_position(engine), seed_position(engine)
    feed.set_price(BTC, 900)
    record_close = auto_close.record_close

    def failing(session: Session, position: Position, *args: Any) -> None:
        if position.id == first:
            raise RuntimeError("panne")
        record_close(session, position, *args)

    monkeypatch.setattr(auto_close, "record_close", failing)
    assert auto_close_pass() == 1
    assert [read(engine, i).status for i in (first, second)] == ["open", "closed"]
    monkeypatch.undo()
    assert auto_close_pass() == 1  # reprise au passage suivant


def test_le_trader_ferme_pendant_le_passage(
    trader: TestClient,
    engine: Engine,
    feed: FakeFeed,
    auto_close_pass: Pass,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La position etait ouverte a la lecture, plus au moment de prendre le verrou."""
    pid = seed_position(engine)
    feed.set_price(BTC, 900)
    lock = auto_close.portfolio.lock_user

    def close_first(session: Session, user_id: int) -> None:
        monkeypatch.setattr(auto_close.portfolio, "lock_user", lock)
        assert trader.post(f"{POSITIONS}/{pid}/close").status_code == 200
        lock(session, user_id)

    monkeypatch.setattr(auto_close.portfolio, "lock_user", close_first)
    assert auto_close_pass() == 0
    assert read(engine, pid).close_reason == "manual"


@pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL absent")
def test_plusieurs_passages_en_meme_temps_ferment_une_fois(
    trader: TestClient, engine: Engine, feed: FakeFeed, auto_close_pass: Pass
) -> None:
    for _ in range(5):
        seed_position(engine)
    feed.set_price(BTC, 900)
    with ThreadPoolExecutor(4) as pool:
        assert sum(pool.map(lambda _: auto_close_pass(), range(4))) == 5


def test_run_auto_close_utilise_la_base_du_service(
    trader: TestClient, engine: Engine, feed: FakeFeed, monkeypatch: pytest.MonkeyPatch
) -> None:
    pid = seed_position(engine)
    feed.set_price(BTC, 900)
    monkeypatch.setattr(position_watch, "engine", engine)
    position_watch.run_auto_close(PriceReader(feed.redis))
    assert read(engine, pid).status == "closed"

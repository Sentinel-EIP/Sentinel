"""#211 : un trader ne lit ni ne modifie jamais les donnees d'un autre.

Alice a un compte, une regle, une position et un journal ; Bob se connecte ensuite."""

from threading import Barrier, Thread
from time import sleep
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, select

from app.models import PaperAccount, Position, RiskCheck, RiskRule
from app.services import gilet
from tests.conftest import TEST_DATABASE_URL, register
from tests.gilet_outils import SAFE_ORDER_BODY, declare_capital, error_code, seed_position


@pytest.fixture
def alice_position(trader: TestClient) -> int:
    trader.put("/risk/rules/max_daily_trades", json={"value": 2, "mode": "block"})
    position_id: int = trader.post("/portfolio/positions", json=SAFE_ORDER_BODY).json()["id"]
    return position_id


@pytest.fixture
def bob(trader: TestClient, engine: Engine, alice_position: int) -> TestClient:
    """Le meme navigateur, connecte a Bob : le cookie d'Alice est remplace."""
    register(trader, engine, "bob@example.com")
    return trader


def test_bob_ne_lit_rien_d_alice(bob: TestClient) -> None:
    assert error_code(bob.get("/portfolio/account")) == (404, "not_found")
    assert bob.get("/portfolio/positions").json() == []
    assert bob.get("/risk/checks").json() == []
    rules = {r["kind"]: r["value"] for r in bob.get("/risk/rules").json()}
    assert rules["max_daily_trades"] == 8  # la valeur par defaut, pas les 2 d'Alice


def test_bob_ne_ferme_pas_la_position_d_alice(
    bob: TestClient, engine: Engine, alice_position: int
) -> None:
    # 404 et non 403 : la reponse ne confirme pas que la position existe.
    r = bob.post(f"/portfolio/positions/{alice_position}/close")
    unknown = bob.post("/portfolio/positions/999999/close")
    assert error_code(r) == (404, "not_found")
    assert r.json() == unknown.json()
    with Session(engine) as s:
        assert s.exec(select(Position.status)).one() == "open"


def test_ce_que_bob_ecrit_ne_touche_pas_alice(bob: TestClient, engine: Engine) -> None:
    declare_capital(bob, 500)  # la position ouverte d'Alice ne l'en empeche pas
    bob.put("/risk/rules/max_daily_trades", json={"value": 1, "mode": "block"})
    with Session(engine) as s:
        assert sorted(s.exec(select(PaperAccount.capital))) == [500, 10_000]
        assert sorted(s.exec(select(RiskRule.value))) == [1, 2]


def test_les_trades_d_alice_ne_comptent_pas_pour_bob(bob: TestClient, engine: Engine) -> None:
    declare_capital(bob)
    for _ in range(8):
        seed_position(engine, "alice@example.com", exit_price=500)
    assert bob.get("/portfolio/account").json()["today"]["trades"] == 0
    assert bob.post("/portfolio/positions", json=SAFE_ORDER_BODY).status_code == 201


@pytest.mark.skipif(not TEST_DATABASE_URL, reason="verrou de ligne : PostgreSQL seulement")
def test_deux_ouvertures_simultanees_ne_depassent_pas_la_limite(
    trader: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """7 trades sur 8 et cinq clics au meme instant : une seule position s'ouvre."""
    journal = gilet._journal

    def slow_journal(*args: Any) -> RiskCheck:
        # Entre le controle et l'enregistrement : sans verrou, les cinq demandes ont
        # toutes le temps de voir « 7 sur 8 ».
        sleep(0.2)
        return journal(*args)

    monkeypatch.setattr(gilet, "_journal", slow_journal)
    for _ in range(7):
        seed_position(engine, exit_price=1_000)
    start = Barrier(5)
    codes: list[int] = []

    def click() -> None:
        start.wait()
        codes.append(trader.post("/portfolio/positions", json=SAFE_ORDER_BODY).status_code)

    threads = [Thread(target=click) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(codes) == [201, 409, 409, 409, 409]

"""Ce que devient un ordre remis a MetaTrader (docs/API.md, 8.6 ; docs/PONT-MT5.md, partie 5) :
il expire, il est execute ou refuse, ou bien Sentinel dit qu'il ne sait pas.

Compte demo de 10 000, BTC a 1 000."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fakeredis import FakeRedis
from fastapi.testclient import TestClient
from sqlmodel import Session

import app.broker.sync
from app.core.config import get_settings
from app.risk.limits import day_start
from tests.faux_ea import FakeEA, pair
from tests.gilet_outils import error_code
from tests.mt5_outils import SAFE, order_status, place, placed, travel

NOW = day_start(datetime.now(UTC)) + timedelta(hours=10)


@pytest.fixture(autouse=True)
def orders_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "MT5_ORDERS_ENABLED", True)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Callable[[float], None]:
    """`clock(30)` : trente secondes apres le debut du test."""

    def at(seconds: float) -> None:
        travel(monkeypatch, NOW + timedelta(seconds=seconds))

    at(0)
    return at


@pytest.fixture
def ea(clock: Callable[[float], None], trader: TestClient, mt5_redis: FakeRedis) -> FakeEA:
    return pair(trader).start()


# ------------------------------------------------------------ expirer, et ne pas savoir
def test_un_ordre_non_remis_expire_apres_trente_secondes(
    trader: TestClient, ea: FakeEA, clock: Callable[[float], None]
) -> None:
    order = placed(trader)
    clock(29.9)
    assert order_status(trader, order) == "waiting"
    clock(30)
    assert order_status(trader, order) == "expired"
    assert ea.sync()["orders"] == []
    assert order_status(trader, order) == "expired"
    placed(trader)  # rien n'est parti : on peut recommencer


def test_un_ordre_expire_pendant_l_attente_du_verrou_n_est_pas_remis(
    trader: TestClient,
    ea: FakeEA,
    clock: Callable[[float], None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Le trader a pu lire « expire, rien n'est parti » : l'ordre ne doit plus partir."""
    order = placed(trader)
    clock(29.9)
    lock_user = app.broker.sync.lock_user

    def slow_lock(session: Session, user_id: int) -> None:
        clock(31)
        lock_user(session, user_id)

    monkeypatch.setattr(app.broker.sync, "lock_user", slow_lock)
    assert ea.sync()["orders"] == []
    assert order_status(trader, order) == "expired"


def test_un_ordre_est_remis_jusqu_a_la_derniere_seconde(
    trader: TestClient, ea: FakeEA, clock: Callable[[float], None]
) -> None:
    placed(trader)
    clock(29.9)
    assert len(ea.sync()["orders"]) == 1


def test_sans_reponse_sentinel_dit_qu_il_ne_sait_pas(
    trader: TestClient, ea: FakeEA, clock: Callable[[float], None]
) -> None:
    ea.desk.silent = True
    order = placed(trader)
    ea.sync()
    clock(39.9)
    ea.sync()
    assert order_status(trader, order) == "sent"
    assert error_code(place(trader)) == (409, "mt5_order_pending")
    clock(40)
    ea.sync()
    assert order_status(trader, order) == "unknown"
    placed(trader)  # le trader a verifie dans MetaTrader


def test_un_resultat_tardif_corrige_l_etat_inconnu(
    trader: TestClient, ea: FakeEA, clock: Callable[[float], None]
) -> None:
    order = placed(trader)
    ea.sync()  # execute, mais MetaTrader perd le reseau avant de le dire
    clock(3_600)
    assert order_status(trader, order) == "unknown"
    ea.sync()
    assert order_status(trader, order) == "filled"


def test_un_resultat_est_acquitte_une_fois_enregistre(trader: TestClient, ea: FakeEA) -> None:
    placed(trader)
    [sent] = ea.sync()["orders"]
    message = ea.message()
    assert ea.send(message).json()["acked_results"] == [sent["client_order_id"]]
    # Cette reponse s'est perdue : l'EA renvoie le meme resultat, deja connu.
    assert ea.sync()["acked_results"] == [sent["client_order_id"]]
    assert ea.sync()["acked_results"] == []


def test_un_deuxieme_resultat_ne_change_rien(trader: TestClient, ea: FakeEA) -> None:
    order = placed(trader)
    ea.sync()
    message = ea.message()
    ea.send(message)
    nothing = dict.fromkeys(("order_id", "position_id", "price", "quantity"))
    refused = {"status": "rejected", "rejected_by": "broker", "reason": "broker_error"}
    message["results"] = [message["results"][0] | nothing | refused]
    assert ea.send(message).status_code == 200
    assert order_status(trader, order) == "filled"


def test_un_resultat_inconnu_est_acquitte(ea: FakeEA) -> None:
    """Sentinel a perdu sa base : l'EA le renverrait sinon a chaque seconde, pour toujours."""
    message = ea.message()
    ea.desk.receive(ea, _order("S-JAMAISVUICI1"), "2000", NOW)
    message["results"] = list(ea.desk.results.values())
    assert ea.send(message).json()["acked_results"] == ["S-JAMAISVUICI1"]


def test_un_long_message_du_courtier_ne_bloque_pas_le_pont(trader: TestClient, ea: FakeEA) -> None:
    ea.desk.broker_refusal = (10006, "broker_error")
    order = placed(trader)
    ea.sync()
    message = ea.message()
    message["results"][0]["message"] = "\x00Refus" + "é" * 5_000
    assert ea.send(message).status_code == 200
    done = trader.get(f"/mt5/orders/{order['client_order_id']}").json()
    assert done["message"] == "Refus" + "é" * 195


def _order(order_id: str) -> dict[str, Any]:
    return SAFE | {"client_order_id": order_id, "expires_at": "2099", "target_price": None}


@pytest.mark.parametrize(
    "change",
    [
        {"price": None},
        {"quantity": None},
        {"position_id": None},
        {"rejected_by": "broker", "reason": "broker_error"},
        {"status": "rejected"},
        {"status": "rejected", "rejected_by": "broker", "reason": "market_closed"},
        {"ts": "2099-01-01T00:00:00Z"},
    ],
)
def test_un_resultat_douteux_est_refuse(
    trader: TestClient, ea: FakeEA, change: dict[str, Any]
) -> None:
    """« Execute » sans prix, ou « refuse » avec une position : Sentinel ne devine pas."""
    order = placed(trader)
    ea.sync()
    message = ea.message()
    message["results"][0] |= change
    refused = ea.send(message)
    assert error_code(refused) == (422, "validation_error")
    assert order_status(trader, order) == "sent"
    # L'EA sait lequel retirer, et le pont continue sans lui.
    assert "results" in refused.json()["error"]["details"][0]["loc"]
    message["results"] = []
    assert ea.send(message).status_code == 200

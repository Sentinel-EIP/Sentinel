"""Quand MetaTrader ne dit pas tout en meme temps (docs/PONT-MT5.md, partie 4) : une fermeture
qui tarde, une position lue juste avant sa fermeture, un message double par le suivant. Une
perte ne doit ni disparaitre, ni compter deux fois."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fakeredis import FakeRedis
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.exc import OperationalError
from sqlmodel import Session, select

import app.broker.sync
from app.models import Mt5Closure
from app.risk.limits import week_start
from tests.faux_ea import FakeEA, pair
from tests.gilet_outils import error_code


@pytest.fixture
def ea(alice: TestClient, mt5_redis: FakeRedis) -> FakeEA:
    return pair(alice).start()


@pytest.fixture
def alice(trader: TestClient) -> TestClient:
    return trader


def complete(client: TestClient) -> bool:
    return bool(client.get("/mt5/bridge").json()["history_complete"])


def position(client: TestClient) -> dict[str, Any]:
    [found] = client.get("/mt5/positions").json()
    return dict(found)


def test_la_fin_d_une_position_deja_fermee_en_partie(alice: TestClient, ea: FakeEA) -> None:
    """0,1 vendu, c'est connu. Le reste se ferme a perte, et cette fermeture-la tarde : la
    premiere ne suffit pas a dire que tout est ferme."""
    pid = ea.open(lots=2)
    ea.sync()
    ea.close(pid, lots=0.1)
    ea.sync()
    ea.set_price(800)
    ea.close(pid)
    late = ea.history.pop()
    for _ in range(3):  # et Sentinel ne l'oublie pas au message suivant
        ea.sync()
        assert (position(alice)["status"], complete(alice)) == ("open", False)
    ea.history.append(late)
    ea.sync()
    assert (position(alice)["status"], complete(alice)) == ("closed", True)
    assert (position(alice)["quantity"], position(alice)["pnl"]) == (2, pytest.approx(-380))


@pytest.mark.parametrize("lots", [0.01, 1.99])
def test_une_fermeture_partielle_qui_tarde(alice: TestClient, ea: FakeEA, lots: float) -> None:
    pid = ea.open(lots=2)
    ea.sync()
    ea.close(pid, lots=lots)
    late = ea.history.pop()
    for _ in range(3):
        ea.sync()
        left = pytest.approx(2 - lots)
        assert (position(alice)["quantity"], complete(alice)) == (left, False)
    ea.history.append(late)
    ea.sync()
    assert complete(alice)


def test_une_fermeture_partielle_tres_en_retard_est_redemandee(
    alice: TestClient, ea: FakeEA, engine: Engine
) -> None:
    """Une autre position s'est fermee bien apres."""
    now = datetime.now(UTC)
    start = max(now - timedelta(minutes=30), week_start(now))
    pid, other = ea.open(lots=2, at=start), ea.open(at=start)
    ea.sync()
    ea.close(pid, lots=1, at=start)
    late = ea.history.pop()
    ea.sync()
    ea.close(other, at=now)
    ea.sync()
    ea.sync()
    ea.history.append(late)
    ea.sync()
    ea.sync()
    assert complete(alice)
    with Session(engine) as s:
        assert len(s.exec(select(Mt5Closure)).all()) == 2


def test_une_position_fermee_en_dix_fois(alice: TestClient, ea: FakeEA) -> None:
    """Les arrondis s'ajoutent, mais rien ne manque."""
    pid = ea.open(lots=1)
    ea.sync()
    for _ in range(9):
        ea.close(pid, lots=0.1)
        ea.sync()
        assert complete(alice)
    ea.close(pid)
    ea.sync()
    assert (position(alice)["status"], complete(alice)) == ("closed", True)


def test_une_position_lue_juste_avant_sa_fermeture(alice: TestClient, ea: FakeEA) -> None:
    """Le meme message la montre ouverte et fermee : Sentinel attend le suivant."""
    pid = ea.open()
    ea.sync()
    before = ea.message()["positions"]
    ea.close(pid)
    message = ea.message() | {"positions": before}
    assert ea.send(message).status_code == 200
    assert not complete(alice)
    ea.accepted |= {c["close_id"] for c in message["closed_positions"]}
    ea.sync()
    assert (position(alice)["status"], complete(alice)) == ("closed", True)


def test_deja_fermee_en_partie_avant_l_appairage(alice: TestClient, mt5_redis: FakeRedis) -> None:
    ea = pair(alice)
    pid = ea.open(lots=1)
    ea.close(pid, lots=0.3)
    ea.start()
    ea.sync()
    assert (position(alice)["quantity"], complete(alice)) == (pytest.approx(0.7), True)
    ea.close(pid)
    ea.sync()
    assert (position(alice)["quantity"], complete(alice)) == (pytest.approx(1), True)


def test_metatrader_rend_d_abord_une_liste_vide(alice: TestClient, mt5_redis: FakeRedis) -> None:
    """Au demarrage, les positions peuvent arriver apres l'historique : celle-ci n'est pas
    fermee, meme si une de ses fermetures est deja connue."""
    ea = pair(alice)
    pid = ea.open(lots=1)
    ea.close(pid, lots=0.3)
    ea.sync()
    message: dict[str, Any] = ea.message() | {"positions": []}
    assert ea.send(message).status_code == 200
    ea.accepted |= {c["close_id"] for c in message["closed_positions"]}
    ea.sync()
    assert (position(alice)["status"], position(alice)["quantity"]) == ("open", pytest.approx(0.7))
    assert complete(alice)


def test_un_renfort_sur_un_compte_netting(alice: TestClient, mt5_redis: FakeRedis) -> None:
    ea = pair(alice, margin_mode="netting").start()
    pid = ea.open(lots=1)
    ea.sync()
    ea.positions[pid].lots = 3  # achete 2 de plus : la meme position grossit
    ea.sync()
    assert complete(alice)
    ea.close(pid, lots=2)
    ea.sync()
    assert (position(alice)["quantity"], complete(alice)) == (1, True)


def test_un_message_double_par_le_suivant(alice: TestClient, ea: FakeEA) -> None:
    """L'EA n'a pas attendu la reponse. L'ancien message montre encore la position ouverte."""
    now = datetime.now(UTC)
    pid = ea.open()
    ea.sync()
    old = ea.message()
    old["account"]["ts"] = (now - timedelta(seconds=2)).isoformat()
    ea.close(pid)
    ea.sync()
    assert error_code(ea.send(old)) == (409, "stale_message")
    assert position(alice)["status"] == "closed"


def test_une_base_en_panne_n_affiche_pas_un_etat_jamais_enregistre(
    alice: TestClient, ea: FakeEA, monkeypatch: pytest.MonkeyPatch
) -> None:
    ea.open()
    real = Session.commit

    def broken(_: Session) -> None:
        raise OperationalError("COMMIT", {}, Exception("base arretee"))

    monkeypatch.setattr(Session, "commit", broken)
    assert ea.send(ea.message()).status_code == 503
    monkeypatch.setattr(Session, "commit", real)
    assert alice.get("/mt5/bridge").json()["connected"] is False
    ea.sync()
    assert alice.get("/mt5/bridge").json()["connected"] is True


def test_l_heure_se_lit_apres_l_attente(
    alice: TestClient, ea: FakeEA, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le verrou etait pris : l'etat est date du moment ou il est enregistre."""
    real = app.broker.sync.lock_user
    waited: list[datetime] = []

    def slow(session: Session, user_id: int) -> None:
        waited.append(datetime.now(UTC))
        real(session, user_id)

    monkeypatch.setattr(app.broker.sync, "lock_user", slow)
    answer = ea.sync()
    assert datetime.fromisoformat(answer["server_time"]) >= waited[0]

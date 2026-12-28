"""Lecture du compte MT5 (docs/PONT-MT5.md, partie 4 ; docs/API.md, 8.2 et 8.3) : ce que
MetaTrader montre est ce que Sentinel affiche."""

from datetime import UTC, datetime, timedelta

import pytest
from fakeredis import FakeRedis
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, select

from app.models import Mt5Closure, Mt5PositionChange
from app.risk.limits import week_start
from tests.conftest import register
from tests.faux_ea import BTCUSD, EURUSD, FakeEA, pair
from tests.gilet_outils import error_code
from tests.pont_outils import count, grow_old, positions


@pytest.fixture
def alice(client: TestClient, engine: Engine, mt5_redis: FakeRedis) -> TestClient:
    register(client, engine, "alice@example.com")
    return client


@pytest.fixture
def ea(alice: TestClient) -> FakeEA:
    return pair(alice).start()


# ------------------------------------------------------------ l'etat du compte
def test_le_solde_du_courtier_s_affiche(alice: TestClient, ea: FakeEA) -> None:
    ea.balance = 9_876.54
    ea.sync()
    state = alice.get("/mt5/bridge").json()
    assert (state["paired"], state["connected"], state["history_complete"]) == (True, True, True)
    assert state["account"] == {
        "account_type": "demo",
        "margin_mode": "hedging",
        "trade_allowed": True,
        "currency": "USD",
        "balance": 9_876.54,
        "equity": 9_876.54,
    }


def test_apres_dix_secondes_sans_nouvelles_metatrader_est_deconnecte(
    alice: TestClient, ea: FakeEA, mt5_redis: FakeRedis
) -> None:
    grow_old(mt5_redis, 9)
    assert alice.get("/mt5/bridge").json()["connected"] is True
    grow_old(mt5_redis, 2)
    state = alice.get("/mt5/bridge").json()
    assert (state["paired"], state["connected"]) == (True, False)
    assert state["account"]["balance"] == 10_000  # le dernier etat connu reste affiche
    ea.sync()
    assert alice.get("/mt5/bridge").json()["connected"] is True


def test_sans_metatrader_rien_a_lire(alice: TestClient) -> None:
    state = alice.get("/mt5/bridge").json()
    assert (state["connected"], state["last_seen_at"], state["account"]) == (False, None, None)
    assert positions(alice) == []


def test_deconnecter_efface_le_solde_mais_garde_l_historique(alice: TestClient, ea: FakeEA) -> None:
    ea.open()
    ea.sync()
    alice.delete("/mt5/bridge")
    assert alice.get("/mt5/bridge").json()["account"] is None
    assert len(positions(alice)) == 1
    assert error_code(ea.send(ea.message())) == (401, "unauthorized")


# ------------------------------------------------------------ les positions
def test_une_position_ouverte_dans_metatrader_apparait(alice: TestClient, ea: FakeEA) -> None:
    pid = ea.open(lots=0.05, stop=950, target=1_100)
    ea.set_price(1_010, spread=2)
    ea.sync()
    [p] = positions(alice, "open")
    assert p["position_id"] == pid
    assert (p["broker_symbol"], p["symbol"]) == (BTCUSD, None)  # BTC n'est pas suivi ici
    assert (p["quantity"], p["entry_price"]) == (0.05, 1_000)
    assert (p["stop_price"], p["target_price"]) == (950, 1_100)
    assert (p["from_sentinel"], p["status"], p["currency"]) == (False, "open", "USD")
    # Un achat se revend au prix de vente du courtier : 1 010, pas 1 012.
    assert (p["current_price"], p["pnl"]) == (1_010, pytest.approx(0.5))


def test_une_vente_se_rachete_au_prix_d_achat(alice: TestClient, ea: FakeEA) -> None:
    ea.open(lots=2, side="short")
    ea.set_price(1_010, spread=5)
    ea.sync()
    [p] = positions(alice)
    assert (p["current_price"], p["pnl"]) == (1_015, pytest.approx(-30))


def test_les_quantites_sont_en_unites_pas_en_lots(alice: TestClient, ea: FakeEA) -> None:
    ea.open(lots=0.1, name=EURUSD)  # 0,1 lot de 100 000 euros
    ea.set_price(1.09, name=EURUSD)
    ea.sync()
    [p] = positions(alice)
    assert (p["quantity"], p["pnl"]) == (10_000, pytest.approx(-100))


def test_le_resultat_est_dans_la_devise_du_compte(alice: TestClient) -> None:
    """Un compte en euros : 100 dollars perdus en valent 90 quand le dollar vaut 0,90."""
    ea = pair(alice, currency="EUR")
    ea.symbols[BTCUSD].rate = 0.9
    ea.start()
    ea.open()
    ea.set_price(900)
    ea.sync()
    [p] = positions(alice)
    assert (p["pnl"], p["currency"]) == (pytest.approx(-90), "EUR")


def test_un_stop_deplace_dans_metatrader_apparait_et_se_retient(
    alice: TestClient, ea: FakeEA, engine: Engine
) -> None:
    pid = ea.open(stop=950, target=1_100)
    ea.sync()
    ea.positions[pid].stop = 900
    ea.sync()
    ea.sync()  # rien n'a bouge : pas de deuxieme ligne
    assert positions(alice)[0]["stop_price"] == 900
    ea.positions[pid].stop = None
    ea.sync()
    assert positions(alice)[0]["stop_price"] is None
    with Session(engine) as s:
        changes = s.exec(select(Mt5PositionChange).order_by(Mt5PositionChange.id)).all()  # type: ignore[arg-type]
        assert [(c.old_stop_price, c.new_stop_price) for c in changes] == [(950, 900), (900, None)]
        assert {(c.old_target_price, c.new_target_price) for c in changes} == {(1_100, 1_100)}


# ------------------------------------------------------------ les fermetures
def test_une_position_fermee_garde_le_resultat_du_courtier(alice: TestClient, ea: FakeEA) -> None:
    pid = ea.open()
    ea.sync()
    ea.set_price(950)
    ea.close(pid, reason="stop_loss")
    ea.history[-1]["pnl"] = -52.5  # frais compris : c'est le courtier qui a raison
    ea.sync()
    [p] = positions(alice)
    assert (p["status"], p["exit_price"], p["close_reason"]) == ("closed", 950, "stop_loss")
    assert (p["pnl"], p["current_price"]) == (-52.5, None)
    assert positions(alice, "open") == []


def test_une_fermeture_partielle_compte_tout_de_suite(
    alice: TestClient, ea: FakeEA, engine: Engine
) -> None:
    pid = ea.open(lots=4)
    ea.sync()
    ea.set_price(900)
    ea.close(pid, lots=3)
    ea.sync()
    [p] = positions(alice, "open")
    assert p["quantity"] == 1
    with Session(engine) as s:
        assert [c.pnl for c in s.exec(select(Mt5Closure))] == [-300]
    ea.set_price(1_100)
    ea.close(pid)
    ea.sync()
    [p] = positions(alice, "closed")
    # 3 vendues a 900 et 1 a 1 100 : 950 en moyenne, 200 perdus au total.
    assert (p["quantity"], p["exit_price"], p["pnl"]) == (4, 950, -200)


def test_une_fermeture_envoyee_deux_fois_ne_compte_qu_une_fois(ea: FakeEA, engine: Engine) -> None:
    pid = ea.open()
    ea.sync()
    ea.close(pid)
    message = ea.message()
    for _ in range(3):
        assert ea.send(message).status_code == 200
    assert count(engine, Mt5Closure) == 1


def test_une_position_absente_reste_ouverte_tant_que_sa_fermeture_manque(
    alice: TestClient, ea: FakeEA
) -> None:
    """L'historique de MT5 arrive parfois un peu apres : la perte ne doit pas disparaitre
    entre les deux."""
    pid = ea.open()
    ea.sync()
    ea.close(pid)
    late = ea.history.pop()
    ea.sync()
    assert positions(alice)[0]["status"] == "open"
    ea.history.append(late)
    ea.sync()
    assert positions(alice)[0]["status"] == "closed"


def test_une_fermeture_qui_apparait_en_retard_n_est_pas_perdue(ea: FakeEA, engine: Engine) -> None:
    """Plus ancienne de quelques minutes que la derniere recue : elle est redemandee."""
    now = datetime.now(UTC)
    first, second = ea.open(), ea.open()
    ea.sync()
    ea.close(second, at=now)
    ea.sync()
    ea.close(first, at=max(now - timedelta(minutes=4), week_start(now)))
    ea.sync()
    assert count(engine, Mt5Closure) == 2


def test_une_fermeture_tres_en_retard_est_redemandee(alice: TestClient, ea: FakeEA) -> None:
    """Une autre position s'est fermee bien apres : sans remonter le temps pour celle qui
    manque, sa perte ne serait jamais connue."""
    now = datetime.now(UTC)
    start = max(now - timedelta(minutes=30), week_start(now))
    lost, other = ea.open(at=start), ea.open(at=start)
    ea.sync()
    ea.close(lost, at=start)
    late = ea.history.pop()
    ea.sync()
    ea.close(other, at=now)
    ea.sync()
    ea.sync()
    ea.history.append(late)
    ea.sync()
    ea.sync()
    assert alice.get("/mt5/positions", params={"status": "open"}).json() == []


def test_le_serveur_ne_redemande_pas_toute_la_semaine(ea: FakeEA) -> None:
    now = datetime.now(UTC)
    ea.close(ea.open(at=now - timedelta(days=7)), at=now)
    wanted = max(week_start(now), now - timedelta(minutes=5)).replace(microsecond=0)
    assert datetime.fromisoformat(ea.sync()["closed_since"]) == wanted


def test_ce_qui_s_est_passe_pendant_une_coupure_arrive_au_retour(
    alice: TestClient, ea: FakeEA, mt5_redis: FakeRedis
) -> None:
    held = ea.open()
    ea.sync()
    ea.close(held)
    ea.close(ea.open())  # ouverte et fermee sans que Sentinel la voie
    kept = ea.open()
    grow_old(mt5_redis, 60)
    ea.restart()
    ea.start()
    assert [p["status"] for p in positions(alice)] == ["open", "closed", "closed"]
    assert positions(alice, "open")[0]["position_id"] == kept


# ------------------------------------------------------------ l'historique de la semaine
def test_l_historique_n_est_complet_qu_au_deuxieme_message(alice: TestClient) -> None:
    """Au premier, « aucune fermeture » veut seulement dire « pas encore demande »."""
    ea = pair(alice)
    ea.close(ea.open())
    answer = ea.sync()
    assert datetime.fromisoformat(answer["closed_since"]) == week_start(datetime.now(UTC))
    assert alice.get("/mt5/bridge").json()["history_complete"] is False
    ea.sync()
    assert alice.get("/mt5/bridge").json()["history_complete"] is True
    assert len(positions(alice, "closed")) == 1


def test_tout_fermer_d_un_coup_arrive_en_plusieurs_fois(
    alice: TestClient, ea: FakeEA, engine: Engine
) -> None:
    """250 fermetures dans la meme seconde, 100 par message : l'historique n'est complet
    qu'une fois tout recu, et il finit par l'etre."""
    at = datetime.now(UTC)
    for _ in range(250):
        ea.close(ea.open(at=at), at=at)
    complete = []
    for _ in range(3):
        ea.sync()
        complete.append(alice.get("/mt5/bridge").json()["history_complete"])
    assert complete == [False, False, True]
    assert count(engine, Mt5Closure) == 250


def test_un_ea_qui_demande_trop_tard_n_est_pas_complet(alice: TestClient, ea: FakeEA) -> None:
    ea.closed_since = datetime.now(UTC).isoformat()
    ea.sync()
    assert alice.get("/mt5/bridge").json()["history_complete"] is False
    ea.sync()
    assert alice.get("/mt5/bridge").json()["history_complete"] is True

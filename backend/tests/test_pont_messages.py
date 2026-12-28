"""Qui a le droit de parler a Sentinel, et ce qu'il accepte (docs/PONT-MT5.md, parties 4 et 7) :
un seul compte, un seul EA, des messages bien formes."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fakeredis import FakeRedis
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, delete, update

import app.broker.sync
from app.models import Mt5Account, Mt5Bridge, Mt5Closure, Mt5Position, Mt5PositionChange, User
from app.services.portfolio import lock_user
from tests.conftest import register
from tests.faux_ea import FakeEA, Symbol, pair
from tests.gilet_outils import error_code
from tests.pont_outils import count, grow_old, positions


@pytest.fixture
def alice(client: TestClient, engine: Engine, mt5_redis: FakeRedis) -> TestClient:
    register(client, engine, "alice@example.com")
    return client


@pytest.fixture
def ea(alice: TestClient) -> FakeEA:
    return pair(alice).start()


# ------------------------------------------------------------ un seul compte, un seul EA
def test_relier_de_nouveau_le_meme_compte_garde_son_historique(
    alice: TestClient, ea: FakeEA, engine: Engine
) -> None:
    """Sinon, refaire l'appairage remettrait la perte du jour a zero."""
    ea.set_price(900)
    ea.close(ea.open())
    ea.sync()
    pair(alice).start()
    assert (count(engine, Mt5Account), count(engine, Mt5Closure)) == (1, 1)


def test_un_autre_compte_mt5_ne_se_melange_pas(
    alice: TestClient, ea: FakeEA, engine: Engine
) -> None:
    ea.open()
    ea.sync()
    ea.login = "7654321@Demo-Server"
    assert error_code(ea.send(ea.message())) == (409, "account_changed")
    assert count(engine, Mt5Account) == 1
    other = pair(alice, login="7654321@Demo-Server").start()
    assert positions(alice) == []  # le compte montre est le nouveau
    other.open()
    other.sync()
    assert len(positions(alice)) == 1


def test_deux_ea_avec_le_meme_jeton(alice: TestClient, ea: FakeEA, mt5_redis: FakeRedis) -> None:
    second = FakeEA(alice, ea.token)
    assert error_code(second.send(second.message())) == (409, "bridge_in_use")
    ea.sync()  # le premier n'est pas derange
    grow_old(mt5_redis, 11)
    second.sync()  # le premier s'est tu : la place est libre
    assert error_code(ea.send(ea.message())) == (409, "bridge_in_use")


def test_un_nouvel_appairage_prend_la_place_tout_de_suite(alice: TestClient, ea: FakeEA) -> None:
    pair(alice).sync()  # sans attendre 10 secondes : l'ancien jeton ne vaut plus rien
    assert error_code(ea.send(ea.message())) == (401, "unauthorized")


def test_chacun_ses_positions(alice: TestClient, ea: FakeEA, engine: Engine) -> None:
    ea.open()
    ea.sync()
    register(alice, engine, "bob@example.com")
    assert positions(alice) == []
    assert alice.get("/mt5/bridge").json()["account"] is None
    bob = pair(alice).start()  # le meme numero de compte : deux comptes Sentinel
    bob.open()
    bob.open()
    bob.sync()
    assert len(positions(alice)) == 2


def test_un_compte_supprime_emporte_tout(ea: FakeEA, engine: Engine) -> None:
    pid = ea.open(stop=900)
    ea.sync()
    ea.positions[pid].stop = 950
    ea.close(ea.open())
    ea.sync()
    with Session(engine) as s:
        s.exec(delete(User))
        s.commit()
    tables = (Mt5Account, Mt5Bridge, Mt5Position, Mt5Closure, Mt5PositionChange)
    assert [count(engine, t) for t in tables] == [0] * 5


def test_deconnecte_pendant_qu_un_message_attend(
    alice: TestClient, ea: FakeEA, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le message est arrive avant la deconnexion et passe apres : il ne remet rien."""

    def revoked_meanwhile(session: Session, user_id: int) -> None:
        session.exec(update(Mt5Bridge).values(revoked_at=datetime.now(UTC)))
        lock_user(session, user_id)

    ea.open()
    monkeypatch.setattr(app.broker.sync, "lock_user", revoked_meanwhile)
    assert error_code(ea.send(ea.message())) == (401, "unauthorized")
    assert count(engine, Mt5Position) == 0


def test_un_etat_illisible_ne_bloque_pas_le_pont(
    alice: TestClient, ea: FakeEA, mt5_redis: FakeRedis
) -> None:
    """Ecrit par une autre version de Sentinel : le message suivant le remplace."""
    [key] = mt5_redis.scan_iter("mt5:live:*")
    mt5_redis.set(key, '{"ancien": 1}')
    assert alice.get("/mt5/bridge").json()["connected"] is False
    ea.sync()
    assert alice.get("/mt5/bridge").json()["connected"] is True


# ------------------------------------------------------------ messages refuses
@pytest.mark.parametrize(
    "name", ["Volatility 75 Index", "EURUSD+", "US30!", "[DAX40]", "S&P500", "EUR/USD", "ÖL.x"]
)
def test_les_noms_des_courtiers(alice: TestClient, ea: FakeEA, name: str) -> None:
    """Un seul nom refuse couperait tout le pont, a chaque message."""
    ea.symbols[name] = Symbol(bid=100, ask=100)
    ea.send_symbols = True
    ea.open(name=name)
    ea.sync()
    assert positions(alice)[0]["broker_symbol"] == name


def test_un_actif_sans_prix_ne_coupe_pas_le_pont(
    alice: TestClient, ea: FakeEA, mt5_redis: FakeRedis
) -> None:
    ea.open()
    ea.symbols["PETROLE"] = Symbol(bid=-37, ask=-36, volume_min=0)
    ea.symbols["XAUUSD"] = Symbol(bid=2_000, ask=2_000)
    ea.open(name="XAUUSD")
    ea.set_price(0, name="XAUUSD")  # MT5 vient de redemarrer : pas encore de prix
    ea.send_symbols = True
    ea.sync()
    gold, btc = positions(alice)
    assert btc["current_price"] == 1_000
    assert (gold["current_price"], gold["pnl"]) == (None, None)  # inconnu, pas 2 000 de perte
    [key] = mt5_redis.scan_iter("mt5:symbols:*")
    assert "XAUUSD" in str(mt5_redis.get(key))
    assert "PETROLE" not in str(mt5_redis.get(key))


def test_plus_de_deux_cents_actifs(alice: TestClient, ea: FakeEA) -> None:
    for i in range(300):
        ea.symbols[f"ACTIF{i}"] = Symbol(1, 1)
    ea.send_symbols = True
    ea.sync()
    assert alice.get("/mt5/bridge").json()["connected"] is True


def _late_quote(m: dict[str, Any]) -> None:
    m["quotes"][0]["ts"] = (datetime.now(UTC) + timedelta(hours=2)).isoformat()


def _clock_one_hour_late(m: dict[str, Any]) -> None:
    m["account"]["ts"] = (datetime.now(UTC) - timedelta(hours=1)).isoformat()


def _closed_tomorrow(m: dict[str, Any]) -> None:
    m["closed_positions"] = [
        m["positions"][0]
        | {
            "close_id": 1,
            "closed_at": (datetime.now(UTC) + timedelta(hours=3)).isoformat(),
            "exit_price": 1,
            "close_reason": "manual",
            "pnl": 0,
        }
    ]


@pytest.mark.parametrize(
    "spoil",
    [
        lambda m: m["positions"][0].update(stopPrice=950),
        lambda m: m["positions"][0].pop("stop_price"),
        lambda m: m["positions"][0].update(stop_price=0),  # MT5 ecrit 0 pour « pas de stop »
        lambda m: m["positions"][0].update(quantity=0),
        lambda m: m["positions"][0].update(position_id=2**63),
        lambda m: m["positions"][0].update(currency="EUR"),
        lambda m: m["positions"][0].update(pnl=12),  # une position ouverte n'a pas de resultat
        lambda m: m["positions"].append(m["positions"][0]),
        lambda m: m["account"].update(account_type="reel"),
        lambda m: m["account"].update(account_ref="1234567"),  # le numero, pas son empreinte
        lambda m: m["quotes"][0].pop("account_rate"),
        lambda m: m.pop("closed_since"),
        lambda m: m["results"].append({"client_order_id": "S-1"}),
        _late_quote,
        _clock_one_hour_late,
        _closed_tomorrow,
    ],
)
def test_un_message_douteux_est_refuse_en_entier(
    alice: TestClient, ea: FakeEA, spoil: Callable[[dict[str, Any]], Any]
) -> None:
    ea.open()
    message = ea.message()
    assert ea.send(message).status_code == 200
    ea.balance = 1
    message = ea.message()
    spoil(message)
    r = ea.send(message)
    assert error_code(r) == (422, "validation_error")
    assert r.json()["error"]["details"]
    assert alice.get("/mt5/bridge").json()["account"]["balance"] == 10_000


def test_le_jeton_du_pont_n_ouvre_que_le_pont(client: TestClient, ea: FakeEA) -> None:
    client.cookies.clear()
    bearer = {"Authorization": f"Bearer {ea.token}"}
    for path in ("/mt5/bridge", "/mt5/positions", "/portfolio/account", "/users/me"):
        assert client.get(path, headers=bearer).status_code == 401
    ea.token = "faux"
    assert error_code(ea.send(ea.message())) == (401, "unauthorized")


def test_une_session_de_l_application_n_ouvre_pas_le_pont(alice: TestClient, ea: FakeEA) -> None:
    assert alice.post("/bridge/sync", json=ea.message()).status_code == 401


def test_un_actif_perdu_par_redis_est_redemande(ea: FakeEA, mt5_redis: FakeRedis) -> None:
    assert ea.sync()["send_symbols"] is False
    mt5_redis.flushall()
    assert ea.sync()["send_symbols"] is True
    assert ea.sync()["send_symbols"] is False

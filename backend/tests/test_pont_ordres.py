"""Envoyer un ordre a MetaTrader (docs/API.md, 8.6 ; docs/PONT-MT5.md, partie 5) : un clic vaut
un ordre au plus, et Sentinel dit quand il ne sait pas ce qu'un ordre est devenu.

Compte demo de 10 000, BTC a 1 000."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fakeredis import FakeRedis
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, select

from app.core.config import get_settings
from app.models import AuditLog, Mt5Order
from app.risk.limits import day_start
from tests.conftest import register
from tests.faux_ea import BTCUSD, EURUSD, FakeEA, pair
from tests.gilet_outils import error_code
from tests.mt5_outils import SAFE, check, limits, lose, order_status, place, placed, travel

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


# ------------------------------------------------------------ du clic a la position
def test_un_clic_ouvre_une_position_chez_le_courtier(trader: TestClient, ea: FakeEA) -> None:
    order = placed(trader, target_price=1_100)
    assert (order["status"], order["entry_price"], order["symbol"]) == ("waiting", 1_000, "BTCUSDC")
    [sent] = ea.sync()["orders"]
    assert sent == {
        "client_order_id": sent["client_order_id"],
        "symbol": "BTCUSDC",
        "broker_symbol": BTCUSD,
        "side": "long",
        "type": "market",
        "quantity": 1,
        "price": None,
        "stop_price": 950,
        "target_price": 1_100,
        "mode": "real",
        "created_at": order["created_at"],
        "expires_at": order["expires_at"],
    }
    assert order_status(trader, order) == "sent"
    ea.sync()
    done = trader.get(f"/mt5/orders/{order['client_order_id']}").json()
    assert (done["status"], done["filled_quantity"], done["filled_price"]) == ("filled", 1, 1_000)
    [position] = trader.get("/mt5/positions").json()
    assert (position["position_id"], position["from_sentinel"]) == (done["position_id"], True)
    assert (position["stop_price"], position["target_price"]) == (950, 1_100)


def test_l_identifiant_tient_dans_un_commentaire_mt5(trader: TestClient, ea: FakeEA) -> None:
    placed(trader)
    [sent] = ea.sync()["orders"]
    assert len(sent["client_order_id"]) <= 20
    assert sent["client_order_id"].startswith("S-")


def test_la_quantite_enregistree_est_celle_du_courtier(trader: TestClient, ea: FakeEA) -> None:
    """0,057 au pas de 0,01 : 0,05, jamais 0,06."""
    order = placed(trader, quantity=0.057)
    ea.sync()
    ea.sync()
    done = trader.get(f"/mt5/orders/{order['client_order_id']}").json()
    assert (done["quantity"], done["filled_quantity"]) == (0.057, 0.05)
    assert trader.get("/mt5/positions").json()[0]["quantity"] == 0.05


@pytest.mark.parametrize(
    ("refusal", "reason"), [((10018, "market_closed"), "market_closed"), (None, "invalid_volume")]
)
def test_un_refus_du_courtier_se_lit(
    trader: TestClient, ea: FakeEA, refusal: tuple[int, str] | None, reason: str
) -> None:
    ea.desk.broker_refusal = refusal
    order = placed(trader, quantity=1 if refusal else 0.005)  # 0.005 : sous le minimum
    ea.sync()
    ea.sync()
    done = trader.get(f"/mt5/orders/{order['client_order_id']}").json()
    assert (done["status"], done["rejected_by"], done["reason"]) == ("rejected", "broker", reason)
    assert trader.get("/mt5/positions").json() == []


# ------------------------------------------------------------ un clic, un ordre
def test_un_double_clic_n_envoie_qu_un_ordre(trader: TestClient, ea: FakeEA) -> None:
    body = {"client_order_id": str(uuid4())}
    first, second = placed(trader, **body), placed(trader, **body)
    assert first == second
    assert len(ea.sync()["orders"]) == 1
    ea.sync()
    # Le navigateur renvoie la demande apres une coupure : toujours le meme ordre.
    assert placed(trader, **body)["status"] == "filled"
    assert ea.sync()["orders"] == []
    assert len(ea.positions) == 1


def test_sans_identifiant_rien_ne_part(trader: TestClient, ea: FakeEA) -> None:
    assert error_code(trader.post("/mt5/orders", json=SAFE)) == (422, "validation_error")
    assert ea.sync()["orders"] == []


def test_le_meme_identifiant_pour_un_autre_ordre(trader: TestClient, ea: FakeEA) -> None:
    """Rendre le premier ferait croire au trader qu'il a envoye ce qu'il vient de saisir."""
    order_id = str(uuid4())
    placed(trader, client_order_id=order_id)
    for change in (
        {"quantity": 2},
        {"side": "short"},
        {"stop_price": 960},
        {"target_price": 1_200},
    ):
        r = place(trader, client_order_id=order_id, **change)
        assert error_code(r) == (422, "validation_error"), change


def test_un_ordre_n_est_remis_qu_une_fois(trader: TestClient, ea: FakeEA) -> None:
    """La reponse s'est perdue en route : Sentinel ne sait pas si l'EA l'a recue. La renvoyer
    pourrait ouvrir deux positions."""
    order = placed(trader)
    lost = ea.send(ea.message())  # l'EA ne lit pas cette reponse
    assert len(lost.json()["orders"]) == 1
    for _ in range(3):
        assert ea.sync()["orders"] == []
    assert order_status(trader, order) == "sent"


def test_un_seul_ordre_a_la_fois(trader: TestClient, ea: FakeEA) -> None:
    """Le gilet ne voit pas encore la position du premier : le deuxieme serait mal juge."""
    placed(trader)
    assert error_code(place(trader)) == (409, "mt5_order_pending")
    ea.sync()  # remis
    assert error_code(place(trader)) == (409, "mt5_order_pending")
    ea.sync()  # execute, et la position est la
    placed(trader)


def test_execute_mais_position_pas_encore_visible(
    trader: TestClient, ea: FakeEA, clock: Callable[[float], None]
) -> None:
    placed(trader)
    ea.sync()
    assert ea.send(ea.message() | {"positions": []}).status_code == 200
    assert error_code(place(trader)) == (409, "mt5_order_pending")
    clock(59)
    assert ea.send(ea.message() | {"positions": []}).status_code == 200
    assert error_code(place(trader)) == (409, "mt5_order_pending")
    # Elle ne viendra plus : ne pas bloquer le trader pour toujours.
    clock(60)
    placed(trader)


# ------------------------------------------------------------ le gilet au moment du clic
def test_le_gilet_est_refait_au_clic(trader: TestClient, ea: FakeEA) -> None:
    assert check(trader)["decision"] == "ok"
    lose(ea, 300)
    ea.sync()
    r = place(trader, acknowledge_warnings=True)  # un blocage ne se confirme pas
    assert error_code(r) == (409, "risk_blocked")
    assert r.json()["error"]["details"]["violations"][0]["kind"] == "max_daily_loss_pct"
    assert ea.sync()["orders"] == []


def test_un_avertissement_se_confirme(trader: TestClient, ea: FakeEA, engine: Engine) -> None:
    order_id = str(uuid4())
    risky = {"quantity": 3, "client_order_id": order_id}  # 150 en jeu : 1,5 %
    assert error_code(place(trader, **risky)) == (409, "risk_warning")
    assert ea.sync()["orders"] == []
    placed(trader, **risky, acknowledge_warnings=True)  # le meme identifiant marche encore
    assert len(ea.sync()["orders"]) == 1
    with Session(engine) as s:
        assert s.exec(select(Mt5Order.acknowledged_warnings)).one() is True


def test_la_limite_touchee_entre_le_clic_et_l_envoi(trader: TestClient, ea: FakeEA) -> None:
    ea.open()
    ea.sync()
    order = placed(trader)
    ea.set_price(690)
    assert ea.sync()["orders"] == []
    done = trader.get(f"/mt5/orders/{order['client_order_id']}").json()
    refused = (done["status"], done["rejected_by"], done["reason"])
    assert refused == ("rejected", "sentinel", "risk_limit")


def test_l_ordre_attend_une_fermeture_manquante(trader: TestClient, ea: FakeEA) -> None:
    """La perte de la position disparue est inconnue : l'ordre pourrait depasser la limite."""
    pid = ea.open()
    ea.sync()
    placed(trader)
    ea.close(pid)
    late = ea.history.pop()
    assert ea.sync()["orders"] == []
    ea.history.append(late)
    assert len(ea.sync()["orders"]) == 1


@pytest.mark.parametrize(
    "levels",
    [
        {"stop_price": 1_000},
        {"stop_price": 1_050},
        {"target_price": 1_000},
        {"target_price": 900},
        {"side": "short", "stop_price": 950},
        {"side": "short", "stop_price": 1_050, "target_price": 1_100},
    ],
)
def test_un_niveau_du_mauvais_cote_ne_part_pas(
    trader: TestClient, ea: FakeEA, levels: dict[str, Any]
) -> None:
    r = place(trader, acknowledge_warnings=True, **levels)
    assert error_code(r) == (422, "validation_error")
    assert ea.sync()["orders"] == []


# ------------------------------------------------------------ qui voit quoi
def test_chacun_ses_ordres(trader: TestClient, ea: FakeEA, engine: Engine) -> None:
    order = placed(trader)
    register(trader, engine, "bob@example.com")
    assert trader.get("/mt5/orders").json() == []
    r = trader.get(f"/mt5/orders/{order['client_order_id']}")
    assert error_code(r) == (404, "not_found")
    bob = pair(trader).start()
    # Le meme identifiant chez un autre trader : un autre ordre.
    placed(trader, client_order_id=order["client_order_id"])
    [to_bob], [to_alice] = bob.sync()["orders"], ea.sync()["orders"]
    assert to_bob["client_order_id"] != to_alice["client_order_id"]


def test_le_resultat_d_un_autre_ne_change_rien(
    trader: TestClient, ea: FakeEA, engine: Engine
) -> None:
    placed(trader)
    ea.sync()
    results = ea.message()["results"]
    register(trader, engine, "bob@example.com")
    bob = pair(trader).start()
    assert bob.send(bob.message() | {"results": results}).status_code == 200
    with Session(engine) as s:
        assert s.exec(select(Mt5Order.status)).one() == "sent"


def test_un_ordre_ne_va_qu_au_metatrader_relie_au_clic(trader: TestClient, ea: FakeEA) -> None:
    order = placed(trader)
    again = pair(trader).start()
    assert again.sync()["orders"] == []
    assert order_status(trader, order) == "waiting"


def test_chaque_etape_est_au_journal(trader: TestClient, ea: FakeEA, engine: Engine) -> None:
    place(trader, quantity=3)
    placed(trader)
    ea.sync()
    ea.sync()
    with Session(engine) as s:
        rows = s.exec(select(AuditLog).where(AuditLog.action.startswith("mt5_order"))).all()  # type: ignore[attr-defined]
    assert [r.action for r in rows] == [
        "mt5_order_refused",
        "mt5_order_confirmed",
        "mt5_order_sent",
        "mt5_order_answered",
    ]
    assert rows[0].detail["check"]["decision"] == "warn"
    assert rows[1].detail["request"]["quantity"] == 1
    assert {r.detail["order"] for r in rows[1:]} == {rows[1].detail["order"]}
    assert rows[3].detail["status"] == "filled"


def test_les_ordres_les_plus_recents_d_abord(trader: TestClient, ea: FakeEA) -> None:
    ids = []
    for _ in range(3):
        ids.append(placed(trader)["client_order_id"])
        ea.sync()
        ea.sync()
    listed = [o["client_order_id"] for o in trader.get("/mt5/orders").json()]
    assert listed == ids[::-1]
    assert len(trader.get("/mt5/orders", params={"limit": 2}).json()) == 2
    assert limits(trader)["today"]["trades"] == 3


def test_les_actifs_et_leurs_quantites_en_unites(trader: TestClient, ea: FakeEA) -> None:
    ea.symbols["ETHUSD"] = ea.symbols[EURUSD]  # un lot de 100 000
    ea.send_symbols = True
    ea.sync()
    btc, eth = trader.get("/mt5/symbols").json()  # EURUSD n'est pas suivi
    assert (btc["broker_symbol"], btc["symbol"]) == (BTCUSD, "BTCUSDC")
    assert (btc["quantity_min"], btc["quantity_max"], btc["quantity_step"]) == (0.01, 10, 0.01)
    assert (eth["quantity_min"], eth["quantity_max"], eth["quantity_step"]) == (1_000, 1e6, 1_000)
    assert (btc["bid"], btc["ask"]) == (1_000, 1_000)

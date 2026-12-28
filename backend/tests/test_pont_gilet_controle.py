"""Controler un ordre avant de l'envoyer au courtier (docs/API.md, 8.5) : les autres limites,
les cas ou Sentinel ne peut pas juger, et les contournements. Memes valeurs que
test_pont_gilet.py : compte de 10 000, BTC a 1 000."""

from datetime import UTC, datetime, timedelta

import pytest
from fakeredis import FakeRedis
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, update

import app.broker.sync
from app.models import Mt5Account
from app.risk.limits import day_start
from tests.conftest import register
from tests.faux_ea import BTCUSD, EURUSD, FakeEA, pair
from tests.gilet_outils import FakeFeed, error_code
from tests.mt5_outils import SAFE, blocked_by, check, limits, lose, travel


@pytest.fixture
def ea(trader: TestClient, mt5_redis: FakeRedis) -> FakeEA:
    return pair(trader).start()


# ------------------------------------------------------------ les autres limites
def test_les_trades_pris_dans_metatrader_comptent(trader: TestClient, ea: FakeEA) -> None:
    for _ in range(7):
        ea.close(ea.open())
    ea.sync()
    assert check(trader)["decision"] == "ok"
    ea.open(lots=0.01)
    ea.sync()
    assert limits(trader)["today"]["trades"] == 8
    assert blocked_by(trader) == ["max_daily_trades"]


def test_une_position_d_hier_n_est_pas_un_trade_du_jour(trader: TestClient, ea: FakeEA) -> None:
    ea.open(at=day_start(datetime.now(UTC)) - timedelta(seconds=1))
    ea.open(at=day_start(datetime.now(UTC)))
    ea.sync()
    assert limits(trader)["today"]["trades"] == 1


def test_l_exposition_compte_toutes_les_positions_du_compte(trader: TestClient, ea: FakeEA) -> None:
    ea.open(lots=5)
    ea.open(lots=0.02, side="short", name=EURUSD)  # 2 000 euros a 1,10 : 2 200 dollars
    ea.sync()
    # 5 000 + 2 200, et 2 800 permis : 2,8 BTC.
    assert blocked_by(trader, quantity=2.8, stop_price=999) == []
    assert blocked_by(trader, quantity=2.81, stop_price=999) == ["max_total_exposure_pct"]


def test_l_exposition_se_compte_dans_la_devise_du_compte(
    trader: TestClient, mt5_redis: FakeRedis
) -> None:
    ea = pair(trader, currency="EUR")
    ea.symbols[BTCUSD].rate = 0.9
    ea.start()
    ea.open(lots=10)  # 10 000 dollars : 9 000 euros, il en reste 1 000
    ea.sync()
    assert blocked_by(trader, quantity=1.1, stop_price=999) == []  # 990 euros
    assert blocked_by(trader, quantity=1.12, stop_price=999) == ["max_total_exposure_pct"]


def test_le_risque_par_trade_au_prix_du_courtier(trader: TestClient, ea: FakeEA) -> None:
    ea.set_price(1_000, spread=10)
    ea.sync()
    # Un achat se fait a 1 010 : 60 en jeu, pas 50.
    verdict = check(trader)
    assert (verdict["entry_price"], verdict["amount_at_risk"]) == (1_010, pytest.approx(60))
    sold = check(trader, side="short", stop_price=1_050)
    assert (sold["entry_price"], sold["amount_at_risk"]) == (1_000, pytest.approx(50))


def test_le_prix_de_binance_ne_sert_pas(trader: TestClient, ea: FakeEA, feed: FakeFeed) -> None:
    feed.set_price("BTCUSDC", 5_000)
    assert check(trader)["entry_price"] == 1_000
    feed.go_offline()
    assert check(trader)["entry_price"] == 1_000


# ------------------------------------------------------------ quand on ne peut pas juger
def test_sans_metatrader_pas_de_verdict(trader: TestClient, mt5_redis: FakeRedis) -> None:
    assert error_code(trader.post("/mt5/check", json=SAFE)) == (409, "mt5_disconnected")
    assert error_code(trader.get("/mt5/limits")) == (404, "not_found")


def test_metatrader_muet_depuis_plus_de_dix_secondes(
    trader: TestClient, mt5_redis: FakeRedis, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = day_start(datetime.now(UTC)) + timedelta(hours=10)
    travel(monkeypatch, now)
    pair(trader).start()
    travel(monkeypatch, now + timedelta(seconds=10))
    assert check(trader)["decision"] == "ok"
    travel(monkeypatch, now + timedelta(seconds=11))
    assert error_code(trader.post("/mt5/check", json=SAFE)) == (409, "mt5_disconnected")


def test_pas_de_verdict_avant_de_connaitre_les_pertes_de_la_semaine(
    trader: TestClient, mt5_redis: FakeRedis
) -> None:
    ea = pair(trader)
    lose(ea, 500)
    ea.sync()
    assert error_code(trader.post("/mt5/check", json=SAFE)) == (409, "mt5_syncing")
    ea.sync()
    assert check(trader)["decision"] == "block"


def test_pas_de_verdict_tant_qu_une_fermeture_manque(trader: TestClient, ea: FakeEA) -> None:
    """La position a disparu et le solde a baisse, mais sa fermeture n'est pas encore dans
    l'historique : ce n'est pas un retrait, et ce n'est pas encore une perte connue."""
    pid = ea.open()
    ea.sync()
    ea.set_price(705)
    ea.close(pid)
    late = ea.history.pop()
    ea.sync()
    assert error_code(trader.post("/mt5/check", json=SAFE)) == (409, "mt5_syncing")
    ea.history.append(late)
    ea.set_price(1_000)
    ea.sync()
    # 2,95 % : la limite n'est pas atteinte, et rien ne l'a cru entre-temps.
    assert limits(trader)["today"]["loss_pct"] == pytest.approx(2.95)
    assert check(trader)["decision"] == "ok"


def test_un_vieux_prix_ne_decide_pas(trader: TestClient, ea: FakeEA) -> None:
    ea.symbols[BTCUSD].quote_age = 61  # marche ferme
    ea.sync()
    assert error_code(trader.post("/mt5/check", json=SAFE)) == (503, "price_unavailable")


def test_une_position_sans_prix_empeche_de_juger(trader: TestClient, ea: FakeEA) -> None:
    """Sa perte est inconnue : la compter pour zero laisserait passer un ordre de trop."""
    ea.open(name=EURUSD, lots=0.01)
    message = ea.message()
    message["quotes"] = [q for q in message["quotes"] if q["broker_symbol"] == BTCUSD]
    assert ea.send(message).status_code == 200
    assert error_code(trader.post("/mt5/check", json=SAFE)) == (503, "price_unavailable")
    assert error_code(trader.get("/mt5/limits")) == (503, "price_unavailable")


@pytest.mark.parametrize("name", [EURUSD, "ETHUSD", "BTCEUR"])
def test_un_actif_que_sentinel_ne_suit_pas(trader: TestClient, ea: FakeEA, name: str) -> None:
    status = 503 if name == "ETHUSD" else 404  # suivi, mais ce courtier n'en donne pas le prix
    r = trader.post("/mt5/check", json=SAFE | {"broker_symbol": name})
    assert r.status_code == status


def test_un_champ_inconnu_est_refuse(trader: TestClient, ea: FakeEA) -> None:
    r = trader.post("/mt5/check", json=SAFE | {"stopPrice": 950})
    assert error_code(r) == (422, "validation_error")


def test_un_montant_demesure_est_refuse(trader: TestClient, ea: FakeEA) -> None:
    r = trader.post("/mt5/check", json=SAFE | {"quantity": 1e9, "stop_price": None})
    assert error_code(r) == (422, "validation_error")


# ------------------------------------------------------------ contournements
def test_relier_un_autre_compte_ne_leve_pas_le_blocage(trader: TestClient, ea: FakeEA) -> None:
    lose(ea, 300)
    ea.sync()
    pair(trader, login="7654321@Autre-Courtier").start()
    assert limits(trader)["today"]["loss_pct"] == 0  # les pertes ne se melangent pas
    assert blocked_by(trader) == ["max_daily_loss_pct"]  # mais le blocage suit le trader


def test_refaire_l_appairage_ne_remet_pas_la_perte_a_zero(trader: TestClient, ea: FakeEA) -> None:
    lose(ea, 290)
    ea.sync()
    again = pair(trader, balance=ea.balance).start()
    assert limits(trader)["today"]["loss_pct"] == pytest.approx(2.9)
    lose(again, 10)
    again.sync()
    assert check(trader)["decision"] == "block"


def test_chacun_ses_limites(trader: TestClient, ea: FakeEA, engine: Engine) -> None:
    lose(ea, 300)
    ea.sync()
    register(trader, engine, "bob@example.com")
    assert error_code(trader.get("/mt5/limits")) == (404, "not_found")
    pair(trader).start()
    assert check(trader)["decision"] == "ok"


def test_un_blocage_perime_ne_compte_plus(trader: TestClient, ea: FakeEA, engine: Engine) -> None:
    with Session(engine) as s:
        past = datetime.now(UTC) - timedelta(seconds=1)
        s.exec(update(Mt5Account).values(loss_blocked_until=past, weekly_loss_blocked_until=past))
        s.commit()
    assert check(trader)["decision"] == "ok"


def test_rien_ne_s_ecrit_au_controle(
    trader: TestClient, ea: FakeEA, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le blocage est retenu par le message de l'EA : controler ne fait que lire."""
    monkeypatch.setattr(app.broker.sync.gilet, "watch", lambda *_: False)
    ea.open()
    ea.set_price(600)
    ea.sync()
    assert check(trader, stop_price=590)["decision"] == "block"
    ea.set_price(1_000)
    ea.sync()
    assert check(trader)["decision"] == "ok"


def test_le_week_end_une_position_en_euros_n_empeche_pas_de_trader_le_bitcoin(
    trader: TestClient, ea: FakeEA
) -> None:
    """Le marche de l'euro est ferme : la position compte au dernier prix connu, 200 de perte."""
    ea.open(lots=0.05, name=EURUSD)  # 5 000 euros : la limite d'exposition est loin
    ea.set_price(1.06, name=EURUSD)
    ea.symbols[EURUSD].quote_age = 86_400
    ea.sync()
    assert limits(trader)["today"]["loss_pct"] == pytest.approx(2)
    assert blocked_by(trader) == []

"""Le gilet sur le compte MT5 (docs/API.md, 8.4) : les pertes du jour et de la semaine, et le
capital sur lequel elles se comptent.

Compte de 10 000 et BTC a 1 000 : 1 % = 100. Limites par defaut : 1 % par trade (avertir),
8 trades, 3 % par jour, 6 % par semaine, 100 % d'exposition (bloquer)."""

from datetime import UTC, datetime, timedelta

import pytest
from fakeredis import FakeRedis
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, select

from app.models import RiskRule, User
from app.risk.limits import day_start, next_midnight, week_start
from tests.faux_ea import BTCUSD, EURUSD, FakeEA, pair
from tests.gilet_outils import FakeFeed, error_code
from tests.mt5_outils import SAFE, blocked_by, check, limits, lose, rule, travel


@pytest.fixture
def ea(trader: TestClient, mt5_redis: FakeRedis) -> FakeEA:
    return pair(trader).start()


# ------------------------------------------------------------ la perte du jour
def test_trois_pour_cent_de_perte_bloquent_les_ordres_mt5(trader: TestClient, ea: FakeEA) -> None:
    lose(ea, 299)
    ea.sync()
    assert check(trader)["decision"] == "ok"
    lose(ea, 1)
    ea.sync()
    verdict = check(trader)
    assert (verdict["decision"], blocked_by(trader)) == ("block", ["max_daily_loss_pct"])
    [violation] = verdict["violations"]
    assert violation["value"] == pytest.approx(3)
    assert datetime.fromisoformat(violation["unblocks_at"]) == next_midnight(datetime.now(UTC))


def test_une_perte_en_cours_compte_comme_une_perte_realisee(trader: TestClient, ea: FakeEA) -> None:
    ea.open()
    ea.set_price(700)
    ea.sync()
    assert limits(trader)["today"]["loss_pct"] == pytest.approx(3)
    assert blocked_by(trader, stop_price=690) == ["max_daily_loss_pct"]


def test_un_gain_en_cours_n_efface_pas_une_perte(trader: TestClient, ea: FakeEA) -> None:
    ea.open()
    ea.open(side="short")
    ea.set_price(700)  # -300 et +300
    ea.sync()
    assert limits(trader)["today"]["loss_pct"] == pytest.approx(3)


def test_le_blocage_tient_meme_si_le_prix_remonte(trader: TestClient, ea: FakeEA) -> None:
    """Personne n'a ouvert Sentinel pendant la chute : le message de l'EA suffit."""
    ea.open()
    ea.set_price(690)
    ea.sync()
    ea.set_price(1_050)
    ea.sync()
    assert limits(trader)["today"]["loss_pct"] == 0
    found = rule(trader, "max_daily_loss_pct")
    assert (found["reached"], found["blocking"]) == (True, True)
    assert check(trader, stop_price=1_000)["decision"] == "block"


def test_en_mode_avertir_rien_n_est_retenu(trader: TestClient, ea: FakeEA, engine: Engine) -> None:
    with Session(engine) as s:
        uid = s.exec(select(User.id)).one()
        s.add(RiskRule(user_id=uid or 0, kind="max_daily_loss_pct", value=3, mode="warn"))
        s.commit()
    ea.open()
    ea.set_price(690)
    ea.sync()
    assert check(trader, stop_price=680)["decision"] == "warn"
    ea.set_price(1_000)
    ea.sync()
    assert check(trader)["decision"] == "ok"


def test_assouplir_attend_minuit_sur_mt5_aussi(trader: TestClient, ea: FakeEA) -> None:
    trader.put("/risk/rules/max_daily_loss_pct", json={"value": 10, "mode": "warn"})
    lose(ea, 300)
    ea.sync()
    assert check(trader)["decision"] == "block"


def test_une_limite_se_regle_une_seule_fois_pour_les_deux(trader: TestClient, ea: FakeEA) -> None:
    lose(ea, 200)
    ea.sync()
    assert check(trader)["decision"] == "ok"
    trader.put("/risk/rules/max_daily_loss_pct", json={"value": 2, "mode": "block"})
    assert blocked_by(trader) == ["max_daily_loss_pct"]


def test_les_pertes_de_mt5_et_de_la_simulation_ne_s_ajoutent_pas(
    trader: TestClient, ea: FakeEA, feed: FakeFeed
) -> None:
    order = {"symbol": "BTCUSDC", "side": "long", "quantity": 2}
    opened = trader.post("/portfolio/positions", json=order | {"stop_price": 960})
    assert opened.status_code == 201
    feed.set_price("BTCUSDC", 900)  # 2 % de perte en simulation
    lose(ea, 200)  # et 2 % sur MT5
    ea.sync()
    assert check(trader)["decision"] == "ok"
    assert trader.get("/portfolio/account").json()["today"]["loss_pct"] == pytest.approx(2)
    assert limits(trader)["today"]["loss_pct"] == pytest.approx(2)
    lose(ea, 100)
    ea.sync()
    assert check(trader)["decision"] == "block"
    simulated = trader.post("/risk/check", json=order | {"quantity": 1, "stop_price": 890})
    assert simulated.json()["decision"] == "ok"


def test_une_fermeture_partielle_a_perte_compte(trader: TestClient, ea: FakeEA) -> None:
    pid = ea.open(lots=4)
    ea.sync()
    ea.set_price(900)
    ea.close(pid, lots=3)
    ea.set_price(1_000)
    ea.sync()
    assert limits(trader)["today"]["loss_pct"] == pytest.approx(3)


def test_un_compte_en_euros_compte_en_euros(trader: TestClient, mt5_redis: FakeRedis) -> None:
    """300 dollars perdus font 270 euros : 2,7 % de 10 000 euros, pas 3 %."""
    ea = pair(trader, currency="EUR")
    ea.symbols[BTCUSD].rate = 0.9
    ea.start()
    ea.open()
    ea.set_price(700)
    ea.sync()
    found = limits(trader)
    assert (found["currency"], found["today"]["loss_pct"]) == ("EUR", pytest.approx(2.7))
    # Et le risque d'une nouvelle position : 50 dollars font 45 euros.
    assert check(trader, stop_price=650)["amount_at_risk"] == pytest.approx(45)


def test_une_paire_en_lots_compte_en_unites(trader: TestClient, ea: FakeEA) -> None:
    ea.open(lots=0.1, name=EURUSD)  # 10 000 euros
    ea.set_price(1.08, name=EURUSD)  # -0,02 : 200 dollars
    ea.sync()
    assert limits(trader)["today"]["loss_pct"] == pytest.approx(2)


# ------------------------------------------------------------ le capital : le solde du courtier
def test_le_capital_est_le_solde_du_debut_de_la_journee(trader: TestClient, ea: FakeEA) -> None:
    """Perdre ne reduit pas la base du calcul : 300 perdus sur 10 000 font 3 %, pas 3,09 %."""
    lose(ea, 250)
    ea.sync()
    found = limits(trader)
    assert (found["capital"], found["today"]["loss_pct"]) == (10_000, pytest.approx(2.5))


def test_un_depot_n_efface_pas_une_limite(trader: TestClient, ea: FakeEA) -> None:
    lose(ea, 290)
    ea.balance += 90_000
    ea.sync()
    assert limits(trader)["capital"] == 10_000
    lose(ea, 10)
    ea.sync()
    assert check(trader)["decision"] == "block"


def test_un_depot_compte_le_lendemain(
    trader: TestClient, mt5_redis: FakeRedis, monkeypatch: pytest.MonkeyPatch
) -> None:
    morning = day_start(datetime.now(UTC)) + timedelta(hours=10)
    travel(monkeypatch, morning)
    ea = pair(trader).start()
    ea.balance += 10_000
    ea.sync()
    assert limits(trader)["capital"] == 10_000
    travel(monkeypatch, next_midnight(morning) + timedelta(hours=10))
    ea.sync()
    assert limits(trader)["capital"] == 20_000


def test_un_retrait_compte_tout_de_suite(trader: TestClient, ea: FakeEA) -> None:
    lose(ea, 200)
    ea.balance -= 5_000
    ea.sync()
    # 200 perdus sur 5 000 : 4 %.
    assert limits(trader)["today"]["loss_pct"] == pytest.approx(4)
    assert check(trader)["decision"] == "block"


def test_le_premier_message_du_jour_retrouve_le_solde_du_matin(
    trader: TestClient, mt5_redis: FakeRedis
) -> None:
    """MetaTrader relie apres coup : les pertes d'avant l'appairage comptent aussi."""
    ea = pair(trader)
    lose(ea, 300)
    ea.start()
    assert limits(trader)["capital"] == 10_000
    assert check(trader)["decision"] == "block"


def test_un_compte_vide(trader: TestClient, mt5_redis: FakeRedis) -> None:
    ea = pair(trader, balance=0).start()
    assert error_code(trader.post("/mt5/check", json=SAFE)) == (409, "conflict")
    assert limits(trader)["capital"] == 0
    # Le compte est alimente : on peut trader sans attendre minuit.
    ea.balance = 10_000
    ea.sync()
    assert check(trader)["decision"] == "ok"


# ------------------------------------------------------------ la semaine
def test_le_blocage_du_jour_finit_a_minuit_celui_de_la_semaine_lundi(
    trader: TestClient, engine: Engine, mt5_redis: FakeRedis, monkeypatch: pytest.MonkeyPatch
) -> None:
    next_monday = week_start(datetime.now(UTC)) + timedelta(days=7)
    monday = day_start(next_monday + timedelta(hours=12))
    travel(monkeypatch, monday + timedelta(hours=10))
    ea = pair(trader).start()
    lose(ea, 300)
    ea.sync()
    assert blocked_by(trader) == ["max_daily_loss_pct"]

    tuesday = next_midnight(monday + timedelta(hours=10))
    travel(monkeypatch, tuesday + timedelta(hours=10))
    ea.sync()
    assert limits(trader)["capital"] == 9_700  # le solde de ce matin
    assert check(trader)["decision"] == "ok"
    # La semaine se compte sur le solde de lundi : 300 + 290 sur 10 000 font 5,9 %.
    lose(ea, 290)
    ea.sync()
    assert limits(trader)["week"]["loss_pct"] == pytest.approx(5.9)
    lose(ea, 10)
    ea.sync()
    assert blocked_by(trader) == ["max_daily_loss_pct", "max_weekly_loss_pct"]

    wednesday = next_midnight(tuesday + timedelta(hours=10))
    travel(monkeypatch, wednesday + timedelta(hours=10))
    ea.sync()
    assert blocked_by(trader) == ["max_weekly_loss_pct"]

    travel(monkeypatch, monday + timedelta(days=7, hours=10))
    ea.sync()
    assert check(trader)["decision"] == "ok"
    assert (limits(trader)["capital"], limits(trader)["week"]["loss_pct"]) == (9_400, 0)

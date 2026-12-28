"""Le gilet sur MT5 quand Sentinel ne sait pas tout (docs/API.md, 8.4) : MetaTrader etait
ferme, ou une fermeture tarde. Une perte connue bloque sans attendre le reste ; un doute ne
bloque jamais.

Compte de 10 000 et BTC a 1 000 : la limite du jour est a 3 % (300), celle de la semaine a
6 % (600)."""

from datetime import UTC, datetime, timedelta

import pytest
from fakeredis import FakeRedis
from fastapi.testclient import TestClient

from app.risk.limits import next_midnight, week_start
from tests.faux_ea import FakeEA, pair
from tests.mt5_outils import blocked_by, limits, lose, travel

TUESDAY = week_start(datetime.now(UTC)) + timedelta(days=1, hours=10)
WEDNESDAY = next_midnight(TUESDAY) + timedelta(hours=10)
NEXT_WEEK = TUESDAY + timedelta(days=7)


@pytest.fixture
def ea(trader: TestClient, mt5_redis: FakeRedis, monkeypatch: pytest.MonkeyPatch) -> FakeEA:
    travel(monkeypatch, TUESDAY)
    return pair(trader).start()


# ------------------------------------------------------------ un depot pendant l'absence
def test_un_depot_fait_metatrader_ferme_ne_cache_pas_une_perte(
    trader: TestClient, ea: FakeEA, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Au premier message du jour, 310 perdus et 10 000 verses : 3,1 %, pas 1,55 %."""
    travel(monkeypatch, WEDNESDAY)
    lose(ea, 310)
    ea.balance += 10_000
    ea.sync()
    assert limits(trader)["capital"] == 10_000
    assert blocked_by(trader) == ["max_daily_loss_pct"]
    ea.sync()  # et le message suivant n'y change rien
    assert limits(trader)["today"]["loss_pct"] == pytest.approx(3.1)


def test_un_depot_ne_cache_pas_non_plus_une_perte_en_cours(
    trader: TestClient, ea: FakeEA, monkeypatch: pytest.MonkeyPatch
) -> None:
    ea.open()
    ea.sync()
    travel(monkeypatch, WEDNESDAY)
    ea.set_price(690)
    ea.balance += 10_000
    ea.sync()
    assert blocked_by(trader, stop_price=680) == ["max_daily_loss_pct"]


def test_un_depot_ne_cache_pas_la_perte_de_la_semaine(
    trader: TestClient, ea: FakeEA, monkeypatch: pytest.MonkeyPatch
) -> None:
    travel(monkeypatch, NEXT_WEEK)
    lose(ea, 610)
    ea.balance += 10_000
    ea.sync()
    assert limits(trader)["week"]["loss_pct"] == pytest.approx(6.1)
    assert blocked_by(trader) == ["max_daily_loss_pct", "max_weekly_loss_pct"]


def test_un_depot_sans_perte_compte_des_le_premier_message_du_jour(
    trader: TestClient, ea: FakeEA, monkeypatch: pytest.MonkeyPatch
) -> None:
    travel(monkeypatch, WEDNESDAY)
    ea.balance += 10_000
    ea.sync()
    assert limits(trader)["capital"] == 20_000


def test_les_pertes_d_hier_ne_passent_pas_pour_un_depot(
    trader: TestClient, ea: FakeEA, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mardi, 200 gagnes puis MetaTrader ferme ; mercredi, 100 perdus. Rien n'a ete verse : le
    capital de mercredi est 10 200."""
    travel(monkeypatch, WEDNESDAY)
    lose(ea, -200, at=TUESDAY + timedelta(hours=1))
    lose(ea, 100)
    ea.sync()
    assert limits(trader)["capital"] == 10_200


# ------------------------------------------------------------ une fermeture tarde
def two_losses_one_late(ea: FakeEA, first: float, late: float) -> dict[str, object]:
    """Deux positions fermees a perte. Le solde a bouge pour les deux, mais la fermeture de la
    seconde n'est pas encore dans l'historique : elle est rendue."""
    one, two = ea.open(), ea.open()
    ea.sync()
    ea.set_price(1_000 - first)
    ea.close(one)
    ea.set_price(1_000 - late)
    ea.close(two)
    ea.set_price(1_000)
    return ea.history.pop()


def test_une_perte_connue_bloque_sans_attendre_les_autres(trader: TestClient, ea: FakeEA) -> None:
    """Et relier un autre compte n'y echappe pas, meme si la fermeture n'arrive jamais."""
    two_losses_one_late(ea, first=400, late=10)
    ea.sync()
    other = pair(trader, login="999@Autre").start()
    other.sync()
    assert blocked_by(trader) == ["max_daily_loss_pct"]


def test_un_solde_inexplique_ne_bloque_pas(trader: TestClient, ea: FakeEA) -> None:
    """290 perdus sur 10 000 font 2,9 %. Le solde a aussi baisse de 150, sans raison connue :
    ce n'est ni un retrait, ni encore une perte."""
    late = two_losses_one_late(ea, first=290, late=150)
    ea.sync()
    found = limits(trader)
    assert (found["capital"], found["today"]["loss_pct"]) == (10_000, pytest.approx(2.9))
    assert found["history_complete"] is False
    assert not any(r["blocking"] for r in found["rules"])
    ea.history.append(late)
    ea.sync()
    found = limits(trader)
    assert (found["history_complete"], found["capital"]) == (True, 10_000)
    assert blocked_by(trader) == ["max_daily_loss_pct"]


def test_une_position_en_double_ne_compte_pas_deux_fois(trader: TestClient, ea: FakeEA) -> None:
    """Lue ouverte puis fermee dans le meme message : 200 perdus, pas 400. Un blocage pose par
    erreur tiendrait jusqu'a minuit."""
    pid = ea.open()
    ea.sync()
    ea.set_price(800)
    before = ea.message()["positions"]
    ea.close(pid)
    assert ea.send(ea.message() | {"positions": before}).status_code == 200
    ea.sync()
    assert limits(trader)["today"]["loss_pct"] == pytest.approx(2)
    assert blocked_by(trader, stop_price=790) == []


def test_le_capital_du_jour_attend_un_message_complet(
    trader: TestClient, ea: FakeEA, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Une fermeture manque au premier message de mercredi : le solde du matin est inconnu."""
    travel(monkeypatch, WEDNESDAY - timedelta(hours=2))
    pid = ea.open()
    ea.sync()
    travel(monkeypatch, next_midnight(WEDNESDAY))
    ea.set_price(710)
    ea.close(pid)
    late = ea.history.pop()
    ea.sync()
    ea.history.append(late)
    ea.sync()
    assert limits(trader)["capital"] == 10_000
    assert limits(trader)["today"]["loss_pct"] == pytest.approx(2.9)


def test_un_gain_qui_tarde_ne_laisse_pas_bloquer_a_tort(trader: TestClient, ea: FakeEA) -> None:
    """200 gagnes, puis 310 perdus : 110 de perte. Mais le gain n'est pas encore arrive."""
    winner, loser = ea.open(), ea.open()
    ea.sync()
    ea.set_price(1_200)
    ea.close(winner)
    late = ea.history.pop()
    ea.set_price(690)
    ea.close(loser)
    ea.set_price(1_000)
    ea.sync()
    ea.history.append(late)
    ea.sync()
    assert limits(trader)["today"]["loss_pct"] == pytest.approx(1.1)
    assert blocked_by(trader) == []


def test_l_historique_arrive_en_plusieurs_fois(
    trader: TestClient, mt5_redis: FakeRedis, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Premier appairage, plus de 100 fermetures : la perte est dans le premier envoi, le gain
    qui la compense dans le second."""
    travel(monkeypatch, TUESDAY)
    ea = pair(trader)
    lose(ea, 310, at=TUESDAY - timedelta(hours=2))
    for _ in range(100):
        lose(ea, 0, at=TUESDAY - timedelta(hours=1))
    lose(ea, -200, at=TUESDAY)
    ea.start()
    for _ in range(3):
        ea.sync()
    found = limits(trader)
    assert (found["history_complete"], found["capital"]) == (True, 10_000)
    assert found["today"]["loss_pct"] == pytest.approx(1.1)
    assert not any(r["blocking"] for r in found["rules"] if r["kind"] == "max_daily_loss_pct")


def test_une_position_disparue_ne_suit_plus_le_prix(trader: TestClient, ea: FakeEA) -> None:
    """Fermee a 900, sa fermeture tarde, et le prix tombe a 600 : 100 perdus, pas 400."""
    pid = ea.open()
    ea.sync()
    ea.set_price(900)
    ea.close(pid)
    late = ea.history.pop()
    ea.set_price(600)
    ea.sync()
    ea.history.append(late)
    ea.sync()
    assert limits(trader)["today"]["loss_pct"] == pytest.approx(1)
    assert blocked_by(trader, stop_price=590) == []


def test_une_perte_d_hier_arrivee_ce_matin_n_est_pas_un_depot(
    trader: TestClient, ea: FakeEA, monkeypatch: pytest.MonkeyPatch
) -> None:
    late = two_losses_one_late(ea, first=0, late=150)
    ea.sync()
    travel(monkeypatch, WEDNESDAY)
    ea.history.append(late)
    lose(ea, 100)
    ea.sync()
    assert limits(trader)["capital"] == 9_850

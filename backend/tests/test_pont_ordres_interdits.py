"""Quand Sentinel n'envoie aucun ordre (docs/API.md, 8.6) : le reglage coupe, l'argent reel, un
compte qui fusionne les positions, MetaTrader ferme."""

from collections.abc import Callable
from typing import Any

import pytest
from fakeredis import FakeRedis
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from tests.faux_ea import FakeEA, pair
from tests.gilet_outils import error_code
from tests.mt5_outils import order_status, place, placed


@pytest.fixture
def switch(monkeypatch: pytest.MonkeyPatch) -> Callable[[bool], None]:
    def to(enabled: bool) -> None:
        monkeypatch.setattr(get_settings(), "MT5_ORDERS_ENABLED", enabled)

    to(True)
    return to


@pytest.fixture
def ea(switch: Callable[[bool], None], trader: TestClient, mt5_redis: FakeRedis) -> FakeEA:
    return pair(trader).start()


def test_l_envoi_est_coupe_par_defaut(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MT5_ORDERS_ENABLED")
    assert Settings(_env_file=None).MT5_ORDERS_ENABLED is False


def test_coupe_le_pont_lit_mais_n_envoie_rien(
    trader: TestClient, ea: FakeEA, switch: Callable[[bool], None]
) -> None:
    assert trader.get("/mt5/bridge").json()["orders_enabled"] is True
    switch(False)
    assert error_code(place(trader)) == (409, "mt5_orders_disabled")
    ea.open()
    assert ea.sync()["orders"] == []
    assert len(trader.get("/mt5/positions").json()) == 1
    assert trader.get("/mt5/bridge").json()["orders_enabled"] is False


REFUSED: list[tuple[dict[str, Any], str]] = [
    ({"account_type": "real"}, "mt5_not_demo"),
    ({"account_type": "contest"}, "mt5_not_demo"),
    ({"margin_mode": "netting"}, "mt5_netting"),
    ({"trade_allowed": False}, "mt5_trading_off"),
]


@pytest.mark.parametrize(("account", "code"), REFUSED)
def test_un_compte_sur_lequel_rien_ne_part(
    trader: TestClient,
    mt5_redis: FakeRedis,
    switch: Callable[[bool], None],
    account: dict[str, Any],
    code: str,
) -> None:
    ea = pair(trader, **account).start()
    assert error_code(place(trader, acknowledge_warnings=True)) == (409, code)
    assert ea.sync()["orders"] == []


@pytest.mark.parametrize(("account", "code"), REFUSED)
def test_verifie_de_nouveau_au_moment_de_remettre(
    trader: TestClient, ea: FakeEA, account: dict[str, Any], code: str
) -> None:
    placed(trader)
    [(name, value)] = account.items()
    setattr(ea, name, value)
    assert ea.sync()["orders"] == []


def test_coupe_entre_le_clic_et_l_envoi(
    trader: TestClient, ea: FakeEA, switch: Callable[[bool], None]
) -> None:
    order = placed(trader)
    switch(False)
    assert ea.sync()["orders"] == []
    assert order_status(trader, order) == "waiting"  # puis expire


def test_metatrader_ferme(
    trader: TestClient, switch: Callable[[bool], None], mt5_redis: FakeRedis
) -> None:
    assert error_code(place(trader)) == (409, "mt5_disconnected")


def test_metatrader_deconnecte_pendant_le_controle(
    trader: TestClient, ea: FakeEA, mt5_redis: FakeRedis
) -> None:
    """L'etat est encore la, mais le pont vient d'etre revoque."""
    [key] = mt5_redis.scan_iter("mt5:live:*")
    state = mt5_redis.get(key)
    assert isinstance(state, str)
    trader.delete("/mt5/bridge")
    mt5_redis.set(key, state)
    assert error_code(place(trader)) == (409, "mt5_disconnected")


def test_rien_ne_part_tant_qu_une_perte_est_inconnue(trader: TestClient, ea: FakeEA) -> None:
    """Une position a moitie vendue, puis fermee a perte : 4 % perdus, mais MetaTrader n'a pas
    encore donne cette derniere fermeture. L'ordre ne doit pas profiter de ce trou."""
    pid = ea.open(lots=2)
    ea.sync()
    ea.close(pid, lots=1)
    ea.sync()
    ea.set_price(600)
    ea.close(pid)
    late = ea.history.pop()
    ea.set_price(1_000)
    ea.sync()
    assert error_code(place(trader)) == (409, "mt5_syncing")
    ea.history.append(late)
    ea.sync()
    assert error_code(place(trader)) == (409, "risk_blocked")

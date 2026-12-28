"""Au meme instant, sur PostgreSQL : deux clics n'envoient qu'un ordre, et deux messages de
MetaTrader ne le recoivent qu'une fois. SQLite n'a pas de verrou de ligne."""

from typing import Any
from uuid import uuid4

import pytest
from fakeredis import FakeRedis
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, func, select

import app.broker.orders
import app.broker.sync
from app.broker.check import check_request
from app.core.config import get_settings
from app.models import Mt5Order
from tests.conftest import TEST_DATABASE_URL
from tests.faux_ea import FakeEA, pair
from tests.mt5_outils import place, placed
from tests.test_double_clic import together

pytestmark = pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL absent")


@pytest.fixture
def ea(monkeypatch: pytest.MonkeyPatch, trader: TestClient, mt5_redis: FakeRedis) -> FakeEA:
    monkeypatch.setattr(get_settings(), "MT5_ORDERS_ENABLED", True)
    return pair(trader).start()


def _slow_down(monkeypatch: pytest.MonkeyPatch, module: Any, name: str) -> None:
    """Le calcul dure : sans le verrou, tous auraient lu la base avant la premiere ecriture."""
    from time import sleep

    real = getattr(module, name)

    def slow(*args: Any) -> Any:
        sleep(0.1)
        return real(*args)

    monkeypatch.setattr(module, name, slow)


@pytest.mark.parametrize("same_id", [True, False], ids=["un formulaire", "deux onglets"])
def test_six_clics_au_meme_instant(
    trader: TestClient,
    ea: FakeEA,
    engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
    same_id: bool,
) -> None:
    assert app.broker.orders.check_request is check_request
    _slow_down(monkeypatch, app.broker.orders, "check_request")
    chosen = {"client_order_id": str(uuid4())} if same_id else {}
    codes = sorted(r.status_code for r in together(6, lambda: place(trader, **chosen)))
    assert codes == ([201] * 6 if same_id else [201] + [409] * 5)
    with Session(engine) as s:
        assert s.exec(select(func.count()).select_from(Mt5Order)).one() == 1


def test_six_messages_au_meme_instant(
    trader: TestClient, ea: FakeEA, monkeypatch: pytest.MonkeyPatch
) -> None:
    """L'EA renvoie son message sans attendre la reponse : l'ordre ne part qu'une fois."""
    placed(trader)
    _slow_down(monkeypatch, app.broker.sync.live, "save_state")
    message = ea.message()
    answers = together(6, lambda: ea.send(message))
    assert [r.status_code for r in answers] == [200] * 6
    assert sum(len(r.json()["orders"]) for r in answers) == 1

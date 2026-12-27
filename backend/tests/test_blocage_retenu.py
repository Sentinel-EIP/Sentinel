"""Un blocage par la perte, annonce au trader ou constate par la surveillance, est retenu meme
si le prix remonte aussitot (#354 ; docs/API.md, 5.2). Capital de 10 000 : 3 % le jour = 300."""

from collections.abc import Iterable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, col, select

from app.feed.latest import PriceReader, get_price_reader
from app.main import app
from app.models import PaperAccount
from app.services import loss_watch, portfolio
from tests.changer_stop_outils import change
from tests.conftest import TEST_DATABASE_URL, register
from tests.gilet_outils import BTC, SAFE, Feed, declare, error_code, seed

POSITIONS = "/portfolio/positions"
SMALL = SAFE | {"quantity": 0.1, "stop_price": 600}


class ThenUp(PriceReader):
    """Le BTC vaut 690 a la premiere lecture, et deja 1 000 a la suivante."""

    def __init__(self, feed: Feed) -> None:
        super().__init__(feed.redis)
        self.feed = feed
        feed.price(BTC, 690)

    def available(self, symbols: Iterable[str], *args: Any) -> Any:
        found = super().available(symbols, *args)
        self.feed.price(BTC, 1_000)
        return found


def retained(engine: Engine) -> list[bool]:
    with Session(engine) as s:
        accounts = s.exec(select(PaperAccount).order_by(col(PaperAccount.user_id)))
        return [a.loss_blocked_until is not None for a in accounts]


@pytest.mark.parametrize("path", [POSITIONS, "/risk/check"])
def test_un_blocage_annonce_tient(
    trader: TestClient, engine: Engine, feed: Feed, path: str
) -> None:
    seed(engine, stop_price=500)  # -310 a 690
    price_reader = ThenUp(feed)
    app.dependency_overrides[get_price_reader] = lambda: price_reader
    answer = trader.post(path, json=SMALL).json()
    verdict = answer if path == "/risk/check" else answer["error"]["details"]
    assert verdict["decision"] == "block"
    assert retained(engine) == [True]
    assert error_code(trader.post(POSITIONS, json=SMALL)) == (409, "risk_blocked")


def test_un_blocage_annonce_en_retirant_son_stop_tient(
    trader: TestClient, engine: Engine, feed: Feed
) -> None:
    pid = seed(engine, stop_price=500)
    price_reader = ThenUp(feed)
    app.dependency_overrides[get_price_reader] = lambda: price_reader
    assert error_code(change(trader, pid, stop_price=None)) == (409, "risk_blocked")
    assert retained(engine) == [True]


def test_une_chute_qui_touche_plusieurs_traders_les_retient_tous(
    trader: TestClient, engine: Engine, feed: Feed
) -> None:
    """Ils sont notes un par un : le dernier ne doit pas etre juge au prix d'apres."""
    emails = ["alice@example.com", "bob@example.com", "carole@example.com"]
    for email in emails:
        if email != emails[0]:
            register(trader, engine, email)
            declare(trader)
        seed(engine, email, stop_price=500)
    with Session(engine) as s:
        assert loss_watch.record_reached_limits(s, ThenUp(feed)) == 3
    assert retained(engine) == [True, True, True]


@pytest.mark.skipif(not TEST_DATABASE_URL, reason="deux connexions : PostgreSQL seulement")
def test_controler_pendant_une_fermeture_n_annonce_pas_un_faux_blocage(
    trader: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """-160 en cours, fermee dans un autre onglet pendant le calcul : comptee en cours puis
    realisee, elle ferait 3,2 %."""
    pid = seed(engine, entry_price=1_160, stop_price=500)
    other = TestClient(app, cookies=trader.cookies, headers=trader.headers)
    period_state = portfolio.period_state

    def after_a_close(*args: Any) -> Any:
        monkeypatch.undo()  # une seule fois : fermer passe aussi par ici
        assert other.post(f"{POSITIONS}/{pid}/close").status_code == 200
        return period_state(*args)

    monkeypatch.setattr(portfolio, "period_state", after_a_close)
    assert trader.post("/risk/check", json=SAFE).json()["decision"] == "ok"
    assert trader.get(POSITIONS).json()[0]["status"] == "closed"
    assert retained(engine) == [False]

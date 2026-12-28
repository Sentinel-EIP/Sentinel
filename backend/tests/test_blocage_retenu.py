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
from tests.changer_stop_outils import request_level_change
from tests.conftest import TEST_DATABASE_URL, register
from tests.gilet_outils import (
    BTC,
    SAFE_ORDER_BODY,
    FakeFeed,
    declare_capital,
    error_code,
    seed_position,
)

POSITIONS = "/portfolio/positions"
SMALL_ORDER_BODY = SAFE_ORDER_BODY | {"quantity": 0.1, "stop_price": 600}


class ThenUp(PriceReader):
    """Le BTC vaut 690 a la premiere lecture, et deja 1 000 a la suivante."""

    def __init__(self, feed: FakeFeed) -> None:
        super().__init__(feed.redis)
        self.feed = feed
        feed.set_price(BTC, 690)

    def available(self, symbols: Iterable[str], *args: Any) -> Any:
        found = super().available(symbols, *args)
        self.feed.set_price(BTC, 1_000)
        return found


def daily_blocks_recorded(engine: Engine) -> list[bool]:
    with Session(engine) as s:
        accounts = s.exec(select(PaperAccount).order_by(col(PaperAccount.user_id)))
        return [a.loss_blocked_until is not None for a in accounts]


@pytest.mark.parametrize("path", [POSITIONS, "/risk/check"])
def test_un_blocage_annonce_tient(
    trader: TestClient, engine: Engine, feed: FakeFeed, path: str
) -> None:
    seed_position(engine, stop_price=500)  # -310 a 690
    price_reader = ThenUp(feed)
    app.dependency_overrides[get_price_reader] = lambda: price_reader
    answer = trader.post(path, json=SMALL_ORDER_BODY).json()
    verdict = answer if path == "/risk/check" else answer["error"]["details"]
    assert verdict["decision"] == "block"
    assert daily_blocks_recorded(engine) == [True]
    assert error_code(trader.post(POSITIONS, json=SMALL_ORDER_BODY)) == (409, "risk_blocked")


def test_un_blocage_annonce_en_retirant_son_stop_tient(
    trader: TestClient, engine: Engine, feed: FakeFeed
) -> None:
    pid = seed_position(engine, stop_price=500)
    price_reader = ThenUp(feed)
    app.dependency_overrides[get_price_reader] = lambda: price_reader
    assert error_code(request_level_change(trader, pid, stop_price=None)) == (409, "risk_blocked")
    assert daily_blocks_recorded(engine) == [True]


def test_durcir_sa_limite_n_annonce_que_ce_qui_est_retenu(
    trader: TestClient, engine: Engine, feed: FakeFeed, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Perte de 2 % a la premiere lecture, prix remonte a la suivante : rien n'est retenu, la
    reponse ne doit pas annoncer un blocage."""
    seed_position(engine, quantity=4, stop_price=None)
    feed.set_price(BTC, 950)
    last_known = PriceReader.last_known

    def then_up(self: PriceReader, symbols: Iterable[str]) -> Any:
        found = last_known(self, symbols)
        feed.set_price(BTC, 1_000)
        return found

    monkeypatch.setattr(PriceReader, "last_known", then_up)
    rule = {"value": 2, "mode": "block"}
    answer = trader.put("/risk/rules/max_daily_loss_pct", json=rule).json()
    assert daily_blocks_recorded(engine) == [False]
    assert (answer["blocking"], answer["blocked_until"]) == (False, None)


def test_une_chute_qui_touche_plusieurs_traders_les_retient_tous(
    trader: TestClient, engine: Engine, feed: FakeFeed
) -> None:
    """Ils sont notes un par un : le dernier ne doit pas etre juge au prix d'apres."""
    emails = ["alice@example.com", "bob@example.com", "carole@example.com"]
    for email in emails:
        if email != emails[0]:
            register(trader, engine, email)
            declare_capital(trader)
        seed_position(engine, email, stop_price=500)
    with Session(engine) as s:
        assert loss_watch.record_reached_limits(s, ThenUp(feed)) == 3
    assert daily_blocks_recorded(engine) == [True, True, True]


@pytest.mark.skipif(not TEST_DATABASE_URL, reason="deux connexions : PostgreSQL seulement")
def test_controler_pendant_une_fermeture_n_annonce_pas_un_faux_blocage(
    trader: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """-160 en cours, fermee dans un autre onglet pendant le calcul : comptee en cours puis
    realisee, elle ferait 3,2 %."""
    pid = seed_position(engine, entry_price=1_160, stop_price=500)
    other = TestClient(app, cookies=trader.cookies, headers=trader.headers)
    period_state = portfolio.period_state

    def after_a_close(*args: Any) -> Any:
        monkeypatch.undo()  # une seule fois : fermer passe aussi par ici
        assert other.post(f"{POSITIONS}/{pid}/close").status_code == 200
        return period_state(*args)

    monkeypatch.setattr(portfolio, "period_state", after_a_close)
    assert trader.post("/risk/check", json=SAFE_ORDER_BODY).json()["decision"] == "ok"
    assert trader.get(POSITIONS).json()[0]["status"] == "closed"
    assert daily_blocks_recorded(engine) == [False]

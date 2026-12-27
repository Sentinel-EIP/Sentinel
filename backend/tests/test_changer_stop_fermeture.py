"""Un stop ou un objectif change apres coup ferme bien la position, et seulement lui (#355 ;
docs/API.md, 5.4). Une unite a 1 000, stop a 950."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import sleep
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event
from sqlmodel import Session

from app.feed.latest import PriceReader
from app.models import Position
from app.services import auto_close, position_change
from tests.changer_stop_outils import INVALID, POSITIONS, levels, request_level_change, traces
from tests.conftest import TEST_DATABASE_URL
from tests.gilet_outils import BTC, FakeFeed, error_code, seed_position

Pass = Callable[[], int]
postgres_only = pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL absent")


@pytest.fixture
def auto_close_pass(engine: Engine, feed: FakeFeed) -> Pass:
    """Un passage de la surveillance, comme le service feed chaque seconde."""

    def run() -> int:
        with Session(engine) as s:
            return auto_close.close_triggered_positions(s, PriceReader(feed.redis))

    return run


def exit_price_and_reason(
    engine: Engine, position_id: int
) -> tuple[float | None, str | None] | None:
    """Prix et raison de la fermeture ; None si la position est encore ouverte."""
    with Session(engine) as s:
        position = s.get(Position, position_id)
        assert position is not None
        if position.status == "open":
            return None
        return position.exit_price, position.close_reason


# --- Un niveau change au-dela du prix d'entree --------------------------------


@pytest.mark.parametrize(
    ("side", "stop", "best", "back"),
    [("long", 950, 1_200, 1_099), ("short", 1_050, 800, 901)],
    ids=["achat", "vente"],
)
def test_un_stop_qui_protege_un_gain_ferme_la_position(
    trader: TestClient,
    engine: Engine,
    feed: FakeFeed,
    auto_close_pass: Pass,
    side: str,
    stop: float,
    best: float,
    back: float,
) -> None:
    pid = seed_position(engine, side=side, stop_price=stop)
    feed.set_price(BTC, best)
    protected = 1_100 if side == "long" else 900
    assert request_level_change(trader, pid, stop_price=protected).status_code == 200
    # Au prix du moment, il reste 100 a perdre : l'ecart jusqu'au stop.
    assert trader.get("/portfolio/account").json()["at_stake"] == 100
    assert auto_close_pass() == 0
    feed.set_price(BTC, back)
    assert auto_close_pass() == 1
    assert exit_price_and_reason(engine, pid) == (back, "stop_loss")
    [position] = trader.get(POSITIONS).json()
    assert position["pnl"] == 99  # sorti en gain


@pytest.mark.parametrize(
    ("side", "stop", "worst", "target"),
    [("long", 700, 800, 900), ("short", 1_300, 1_200, 1_100)],
    ids=["achat", "vente"],
)
def test_un_objectif_ramene_dans_la_perte_ferme_la_position(
    trader: TestClient,
    engine: Engine,
    feed: FakeFeed,
    auto_close_pass: Pass,
    side: str,
    stop: float,
    worst: float,
    target: float,
) -> None:
    pid = seed_position(engine, side=side, stop_price=stop)
    feed.set_price(BTC, worst)
    assert request_level_change(trader, pid, target_price=target).status_code == 200
    assert auto_close_pass() == 0
    feed.set_price(BTC, target)
    assert auto_close_pass() == 1
    assert exit_price_and_reason(engine, pid) == (target, "take_profit")


# --- Un niveau que le trader n'a pas change garde l'ancienne regle ------------


def test_changer_l_objectif_ne_reveille_pas_un_vieux_stop_ignore(
    trader: TestClient, engine: Engine, feed: FakeFeed, auto_close_pass: Pass
) -> None:
    # Achat a 1 000 avec un stop a 1 100, ignore depuis l'ouverture. S'il comptait, la
    # position se fermerait des le passage suivant.
    pid = seed_position(engine, stop_price=1_100)
    assert request_level_change(trader, pid, target_price=1_300).status_code == 200
    assert auto_close_pass() == 0
    assert request_level_change(trader, pid, target_price=1_200).status_code == 200
    feed.set_price(BTC, 1_199)
    assert auto_close_pass() == 0
    feed.set_price(BTC, 1_200)
    assert auto_close_pass() == 1
    assert exit_price_and_reason(engine, pid) == (1_200, "take_profit")


def test_changer_le_stop_ne_reveille_pas_un_vieil_objectif_ignore(
    trader: TestClient, engine: Engine, feed: FakeFeed, auto_close_pass: Pass
) -> None:
    pid = seed_position(engine, target_price=900)
    assert request_level_change(trader, pid, stop_price=960).status_code == 200
    assert auto_close_pass() == 0
    feed.set_price(BTC, 960)
    assert auto_close_pass() == 1
    assert exit_price_and_reason(engine, pid) == (960, "stop_loss")


def test_remplacer_un_stop_ignore_le_rend_actif(
    trader: TestClient, engine: Engine, feed: FakeFeed, auto_close_pass: Pass
) -> None:
    pid = seed_position(engine, stop_price=1_100)
    feed.set_price(BTC, 1_200)
    assert request_level_change(trader, pid, stop_price=1_150).status_code == 200
    feed.set_price(BTC, 1_150)
    assert auto_close_pass() == 1
    assert exit_price_and_reason(engine, pid) == (1_150, "stop_loss")


@pytest.mark.parametrize(
    ("side", "field", "level", "too_soon", "price"),
    [
        ("long", "stop_price", 1_100, 1_050, 1_200),
        ("short", "stop_price", 900, 950, 800),
        ("long", "target_price", 900, 950, 850),
        ("short", "target_price", 1_100, 1_050, 1_150),
    ],
)
def test_renvoyer_un_niveau_ignore_le_met_en_place(
    trader: TestClient,
    engine: Engine,
    feed: FakeFeed,
    auto_close_pass: Pass,
    side: str,
    field: str,
    level: float,
    too_soon: float,
    price: float,
) -> None:
    """La position affiche ce niveau depuis l'ouverture, mais il est ignore. Repondre « deja en
    place » laisserait le trader croire qu'il est protege."""
    at_opening: dict[str, Any] = {"stop_price": None} | {field: level}
    pid = seed_position(engine, side=side, **at_opening)
    feed.set_price(BTC, too_soon)
    assert (
        error_code(request_level_change(trader, pid, **{field: level})) == INVALID
    )  # atteint a ce prix
    feed.set_price(BTC, price)
    assert auto_close_pass() == 0
    assert request_level_change(trader, pid, **{field: level}).status_code == 200
    # Il n'y avait rien d'actif avant. La seconde fois, il est vraiment en place.
    expected = (None, level, None, None) if field == "stop_price" else (None, None, None, level)
    assert request_level_change(trader, pid, **{field: level}).status_code == 200
    assert traces(engine, pid) == [expected]
    assert auto_close_pass() == 0
    feed.set_price(BTC, level)
    assert auto_close_pass() == 1
    reason = "stop_loss" if field == "stop_price" else "take_profit"
    assert exit_price_and_reason(engine, pid) == (level, reason)


# --- L'ancien niveau ne compte plus -------------------------------------------


@pytest.mark.parametrize("new_stop", [920, None])
def test_l_ancien_stop_ne_ferme_plus(
    trader: TestClient,
    engine: Engine,
    feed: FakeFeed,
    auto_close_pass: Pass,
    new_stop: float | None,
) -> None:
    pid = seed_position(engine)
    r = request_level_change(trader, pid, stop_price=new_stop, acknowledge_warnings=True)
    assert r.status_code == 200
    feed.set_price(BTC, 940)
    assert auto_close_pass() == 0
    feed.set_price(BTC, 920)
    assert auto_close_pass() == (1 if new_stop else 0)


def test_un_stop_change_pendant_le_passage_est_relu(
    trader: TestClient,
    engine: Engine,
    feed: FakeFeed,
    auto_close_pass: Pass,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La position etait a fermer a la lecture ; le prix remonte, et le trader eloigne son stop
    juste avant que le passage prenne le verrou."""
    pid = seed_position(engine)
    feed.set_price(BTC, 945)
    lock = auto_close.portfolio.lock_user

    def change_first(session: Session, user_id: int) -> None:
        monkeypatch.setattr(auto_close.portfolio, "lock_user", lock)
        feed.set_price(BTC, 1_000)
        assert request_level_change(trader, pid, stop_price=920).status_code == 200
        lock(session, user_id)

    monkeypatch.setattr(auto_close.portfolio, "lock_user", change_first)
    assert auto_close_pass() == 0
    assert exit_price_and_reason(engine, pid) is None


def test_changer_une_position_ne_reveille_pas_le_stop_ignore_d_une_autre(
    trader: TestClient, engine: Engine, auto_close_pass: Pass
) -> None:
    ignored = seed_position(engine, stop_price=1_100)
    assert request_level_change(trader, seed_position(engine), stop_price=960).status_code == 200
    assert (auto_close_pass(), exit_price_and_reason(engine, ignored)) == (0, None)


def test_un_passage_lit_toutes_les_positions_en_une_requete(
    trader: TestClient, engine: Engine, auto_close_pass: Pass
) -> None:
    # Chaque seconde, pour tous les traders : jamais une requete par position.
    for _ in range(5):
        request_level_change(trader, seed_position(engine), stop_price=960)
    seen: list[str] = []

    def record(_: Any, __: Any, statement: str, *___: Any) -> None:
        seen.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    assert auto_close_pass() == 0
    event.remove(engine, "before_cursor_execute", record)
    assert len(seen) == 1


# --- En meme temps (PostgreSQL : SQLite ignore les verrous de ligne) ----------


@postgres_only
def test_des_changements_simultanes_s_enchainent_jusqu_a_la_fermeture(
    trader: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Chaque changement part du stop laisse par le precedent, et aucun ne passe apres la
    fermeture : sans le verrou, tous partiraient de 950."""
    pid = seed_position(engine)
    allows_bigger_loss, one_is_running = position_change.allows_bigger_loss, Event()

    def slow(*args: Any) -> bool:
        one_is_running.set()
        sleep(0.05)  # les autres ont le temps de lire la position, s'ils n'attendent pas
        return allows_bigger_loss(*args)

    monkeypatch.setattr(position_change, "allows_bigger_loss", slow)
    with ThreadPoolExecutor(6) as pool:
        changes = [
            pool.submit(request_level_change, trader, pid, stop_price=951 + i) for i in range(3)
        ]
        assert one_is_running.wait(timeout=10)
        closing = pool.submit(trader.post, f"{POSITIONS}/{pid}/close")
        changes += [
            pool.submit(request_level_change, trader, pid, stop_price=961 + i) for i in range(2)
        ]
    assert closing.result().status_code == 200
    statuses = [c.result().status_code for c in changes]
    assert set(statuses) <= {200, 409}
    found = traces(engine, pid)
    assert len(found) == statuses.count(200) > 0
    assert [old for old, *_ in found] == [950] + [new for _, new, *_ in found[:-1]]
    assert levels(trader, pid)[0] == found[-1][1]
    assert exit_price_and_reason(engine, pid) == (1_000, "manual")


@postgres_only
def test_un_changement_et_un_passage_simultanes_sont_coherents(
    trader: TestClient, engine: Engine, feed: FakeFeed, auto_close_pass: Pass
) -> None:
    """Le stop est touche et le trader l'eloigne au meme moment : la position se ferme, ou
    garde le nouveau stop. Jamais les deux."""
    pids = [seed_position(engine, quantity=0.1) for _ in range(12)]
    feed.set_price(BTC, 945)
    with ThreadPoolExecutor(6) as pool:
        passes = [pool.submit(auto_close_pass) for _ in range(2)]
        answers = list(
            pool.map(lambda pid: request_level_change(trader, pid, stop_price=900), pids)
        )
    count = sum(p.result() for p in passes)
    assert {r.status_code for r in answers} <= {200, 409}
    for pid, answer in zip(pids, answers, strict=True):
        expected = None if answer.status_code == 200 else (945, "stop_loss")
        assert exit_price_and_reason(engine, pid) == expected
    assert count == [r.status_code for r in answers].count(409)

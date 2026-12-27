"""Une limite de perte touchee est retenue, meme si personne n'ouvre Sentinel (#354 ;
docs/API.md, 5.2). Capital de 10 000 : 3 % le jour = 300, 6 % la semaine = 600."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event
from sqlmodel import Session, select

from app.feed import position_watch
from app.feed.latest import PriceReader
from app.models import Asset, PaperAccount, Position, RiskRule, User
from app.risk.limits import LimitKind, next_midnight, period_end, week_start
from app.services import loss_block, loss_watch
from tests.conftest import TEST_DATABASE_URL, register
from tests.gilet_outils import (
    BTC,
    ETH,
    SAFE_ORDER_BODY,
    FakeFeed,
    declare_capital,
    error_code,
    seed_position,
    yesterday,
)

POSITIONS = "/portfolio/positions"
Pass = Callable[[], int]


@pytest.fixture
def loss_watch_pass(engine: Engine, feed: FakeFeed) -> Pass:
    """Un passage de la surveillance, comme le service feed chaque seconde."""

    def run() -> int:
        with Session(engine) as s:
            return loss_watch.record_reached_limits(s, PriceReader(feed.redis))

    return run


def user_id(s: Session, email: str) -> int:
    user = s.exec(select(User).where(User.email == email)).one()
    assert user.id is not None
    return user.id


def account(engine: Engine, email: str = "alice@example.com") -> PaperAccount:
    with Session(engine) as s:
        found = s.get(PaperAccount, user_id(s, email))
        assert found is not None
        return found


def set_account_fields(engine: Engine, **values: Any) -> None:
    """Modifie directement le compte d'Alice."""
    with Session(engine) as s:
        found = s.get(PaperAccount, user_id(s, "alice@example.com"))
        assert found is not None
        for name, value in values.items():
            setattr(found, name, value)
        s.add(found)
        s.commit()


def set_rule(engine: Engine, kind: str, value: float, mode: str, **pending: Any) -> None:
    with Session(engine) as s:
        uid = user_id(s, "alice@example.com")
        s.add(RiskRule(user_id=uid, kind=kind, value=value, mode=mode, **pending))
        s.commit()


def ago(**delta: float) -> datetime:
    return datetime.now(UTC) - timedelta(**delta)


# --- La limite touchee pendant que personne ne regarde -------------------------


def test_la_perte_passagere_bloque_quand_meme(
    trader: TestClient, engine: Engine, feed: FakeFeed, loss_watch_pass: Pass
) -> None:
    seed_position(engine)
    feed.set_price(BTC, 700.01)
    assert loss_watch_pass() == 0
    feed.set_price(BTC, 680)  # -320 : la limite est touchee, personne ne regarde
    assert loss_watch_pass() == 1
    feed.set_price(BTC, 1_000)  # le prix remonte avant que le trader revienne
    r = trader.post(POSITIONS, json=SAFE_ORDER_BODY)
    assert error_code(r) == (409, "risk_blocked")
    [violation] = r.json()["error"]["details"]["violations"]
    assert datetime.fromisoformat(violation["unblocks_at"]) == next_midnight(datetime.now(UTC))


def test_une_fois_note_la_surveillance_n_ecrit_plus_rien(
    trader: TestClient, engine: Engine, feed: FakeFeed, loss_watch_pass: Pass
) -> None:
    seed_position(engine)
    feed.set_price(BTC, 680)
    assert [loss_watch_pass(), loss_watch_pass()] == [1, 0]


def test_la_semaine_se_retient_aussi(
    trader: TestClient, engine: Engine, feed: FakeFeed, loss_watch_pass: Pass
) -> None:
    earlier = week_start(datetime.now(UTC)) + timedelta(milliseconds=1)
    seed_position(engine, exit_price=710, opened_at=earlier, closed_at=earlier)  # -290 depuis lundi
    set_rule(engine, "max_daily_loss_pct", 10, "block")
    seed_position(engine)
    feed.set_price(BTC, 691)
    assert loss_watch_pass() == 0  # 599
    feed.set_price(BTC, 690)
    assert loss_watch_pass() == 1
    found = account(engine)
    assert found.loss_blocked_until is None
    assert found.weekly_loss_blocked_until is not None
    until = found.weekly_loss_blocked_until.replace(tzinfo=UTC)
    assert until == period_end(LimitKind.WEEKLY_LOSS, datetime.now(UTC))


def test_une_hausse_de_capital_ne_cache_pas_la_perte_de_la_semaine(
    trader: TestClient, engine: Engine, feed: FakeFeed, loss_watch_pass: Pass
) -> None:
    monday = period_end(LimitKind.WEEKLY_LOSS, datetime.now(UTC))
    set_account_fields(engine, capital=100_000, week_capital=10_000, week_capital_until=monday)
    seed_position(engine)
    feed.set_price(BTC, 400)  # -600 : 0,6 % du capital, mais 6 % de celui du debut de semaine
    assert loss_watch_pass() == 1
    found = account(engine)
    assert (found.loss_blocked_until, found.weekly_loss_blocked_until is None) == (None, False)


def test_une_vente_perd_quand_le_prix_monte(
    trader: TestClient, engine: Engine, feed: FakeFeed, loss_watch_pass: Pass
) -> None:
    seed_position(engine, side="short", stop_price=2_000)
    feed.set_price(BTC, 700)
    assert loss_watch_pass() == 0
    feed.set_price(BTC, 1_300)
    assert loss_watch_pass() == 1


def test_un_gain_deja_encaisse_aujourd_hui_compense(
    trader: TestClient, engine: Engine, feed: FakeFeed, loss_watch_pass: Pass
) -> None:
    seed_position(engine, exit_price=1_100)  # +100 encaisses
    seed_position(engine)
    feed.set_price(BTC, 601)
    assert loss_watch_pass() == 0  # 399 - 100 : sous 300
    feed.set_price(BTC, 600)
    assert loss_watch_pass() == 1


def test_un_gain_d_hier_ne_compense_pas_la_perte_du_jour(
    trader: TestClient, engine: Engine, feed: FakeFeed, loss_watch_pass: Pass
) -> None:
    seed_position(engine, exit_price=1_500, opened_at=yesterday(), closed_at=yesterday())
    seed_position(engine)
    feed.set_price(BTC, 700)
    assert loss_watch_pass() == 1
    assert account(engine).loss_blocked_until is not None


def test_la_position_gagnante_d_a_cote_n_efface_rien(
    trader: TestClient, engine: Engine, feed: FakeFeed, loss_watch_pass: Pass
) -> None:
    seed_position(engine)
    seed_position(engine, symbol=ETH, entry_price=100, quantity=10, stop_price=90)
    feed.set_price(ETH, 200)  # +1 000
    feed.set_price(BTC, 700)
    assert loss_watch_pass() == 1


# --- Rien n'est retenu a tort -------------------------------------------------


def test_en_mode_avertir_rien_n_est_retenu(
    trader: TestClient, engine: Engine, feed: FakeFeed, loss_watch_pass: Pass
) -> None:
    set_rule(engine, "max_daily_loss_pct", 3, "warn")
    set_rule(engine, "max_weekly_loss_pct", 6, "warn")
    seed_position(engine)
    feed.set_price(BTC, 300)
    assert loss_watch_pass() == 0


def test_une_limite_assouplie_depuis_minuit_ne_bloque_plus(
    trader: TestClient, engine: Engine, feed: FakeFeed, loss_watch_pass: Pass
) -> None:
    pending = {"pending_value": 5, "pending_mode": "block", "pending_effective_at": ago(seconds=1)}
    set_rule(engine, "max_daily_loss_pct", 3, "block", **pending)
    seed_position(engine)
    feed.set_price(BTC, 501)
    assert loss_watch_pass() == 0
    feed.set_price(BTC, 500)
    assert loss_watch_pass() == 1


def test_une_hausse_de_capital_echue_compte(
    trader: TestClient,
    engine: Engine,
    feed: FakeFeed,
    loss_watch_pass: Pass,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_account_fields(engine, pending_capital=100_000, pending_effective_at=ago(seconds=1))
    seed_position(engine)
    feed.set_price(BTC, 600)  # 400 : 4 % de 10 000, mais 0,4 % de 100 000
    # Vu des la premiere lecture : pas un verrou par seconde pour rien.
    monkeypatch.setattr(loss_block, "record_blocks", lambda *_: pytest.fail("verrou inutile"))
    assert loss_watch_pass() == 0


@pytest.mark.parametrize("cut", ["flux coupe", "prix vieux de deux minutes"])
def test_un_vieux_prix_ne_bloque_pas(
    trader: TestClient, engine: Engine, feed: FakeFeed, loss_watch_pass: Pass, cut: str
) -> None:
    seed_position(engine)
    feed.set_price(BTC, 600, age=0 if cut == "flux coupe" else 120)
    if cut == "flux coupe":
        feed.go_offline()
    assert loss_watch_pass() == 0
    feed.go_online()
    feed.set_price(BTC, 1_000)
    assert loss_watch_pass() == 0
    assert trader.post(POSITIONS, json=SAFE_ORDER_BODY).status_code == 201


def test_une_position_qui_se_ferme_pendant_le_passage_ne_compte_pas_double(
    trader: TestClient,
    engine: Engine,
    feed: FakeFeed,
    loss_watch_pass: Pass,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """-200 en cours, fermee entre la lecture des positions et celle des resultats : comptee
    en cours puis realisee, elle ferait 4 % et bloquerait a tort."""
    pid = seed_position(engine)
    feed.set_price(BTC, 800)
    read = loss_watch._unrealized_losses_by_user

    def then_close(*args: Any) -> dict[int, float]:
        found = read(*args)
        with Session(engine) as other:
            p = other.get(Position, pid)
            assert p is not None
            p.status, p.close_reason, p.exit_price = "closed", "manual", 800
            p.closed_at = p.opened_at + timedelta(milliseconds=1)
            other.add(p)
            other.commit()
        return found

    monkeypatch.setattr(loss_watch, "_unrealized_losses_by_user", then_close)
    assert loss_watch_pass() == 0
    assert account(engine).loss_blocked_until is None


# --- Plusieurs actifs, plusieurs traders --------------------------------------


def test_un_actif_sans_prix_n_empeche_pas_de_compter_les_autres(
    trader: TestClient, engine: Engine, feed: FakeFeed, loss_watch_pass: Pass
) -> None:
    # Un gain n'efface jamais une perte : 320 perdus sur le BTC suffisent, quel que soit
    # le prix de l'ETH.
    seed_position(engine)
    seed_position(engine, symbol=ETH, entry_price=100, stop_price=90)
    feed.set_price(ETH, 100, age=120)
    feed.set_price(BTC, 680)
    assert loss_watch_pass() == 1


def test_un_actif_retire_du_suivi_compte_a_son_dernier_prix(
    trader: TestClient, engine: Engine, feed: FakeFeed, loss_watch_pass: Pass
) -> None:
    seed_position(engine, symbol=ETH, entry_price=100, quantity=5, stop_price=90)
    with Session(engine) as s:
        s.exec(select(Asset).where(Asset.symbol == ETH)).one().is_active = False
        s.commit()
    feed.set_price(ETH, 60, age=3_600)  # -200, pour toujours
    seed_position(engine)
    feed.set_price(BTC, 901)
    assert loss_watch_pass() == 0
    feed.set_price(BTC, 900)
    assert loss_watch_pass() == 1


@pytest.fixture
def three_trader_emails(trader: TestClient, engine: Engine, feed: FakeFeed) -> list[str]:
    """Alice et Carole perdent 320, Bob ne perd que 20."""
    emails = ["alice@example.com", "bob@example.com", "carole@example.com"]
    for email, quantity in zip(emails, [16, 1, 16], strict=True):
        if email != emails[0]:
            register(trader, engine, email)
            declare_capital(trader)
        seed_position(engine, email, symbol=ETH, entry_price=100, quantity=quantity, stop_price=50)
    feed.set_price(ETH, 80)
    return emails


def daily_blocks_recorded(engine: Engine, emails: list[str]) -> list[bool]:
    return [account(engine, e).loss_blocked_until is not None for e in emails]


def test_chacun_sa_perte(
    three_trader_emails: list[str], engine: Engine, loss_watch_pass: Pass
) -> None:
    assert loss_watch_pass() == 2
    assert daily_blocks_recorded(engine, three_trader_emails) == [True, False, True]


def test_un_echec_ne_retient_pas_les_autres(
    three_trader_emails: list[str],
    engine: Engine,
    loss_watch_pass: Pass,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    note, first = loss_block.record_blocks, account(engine).user_id

    def failing(session: Session, uid: int, *args: Any) -> bool:
        if uid == first:
            raise RuntimeError("panne")
        return note(session, uid, *args)

    monkeypatch.setattr(loss_block, "record_blocks", failing)
    assert loss_watch_pass() == 1
    assert daily_blocks_recorded(engine, three_trader_emails) == [False, False, True]
    monkeypatch.undo()
    assert loss_watch_pass() == 1  # repris au passage suivant
    assert daily_blocks_recorded(engine, three_trader_emails) == [True, False, True]


def test_le_nombre_de_requetes_ne_depend_pas_du_nombre_de_traders(
    three_trader_emails: list[str], engine: Engine, loss_watch_pass: Pass
) -> None:
    loss_watch_pass()  # les blocages sont notes : il ne reste que la lecture
    queries: list[str] = []
    event.listen(engine, "before_cursor_execute", lambda *a: queries.append(a[2]))
    loss_watch_pass()
    assert 0 < len(queries) <= 6


def test_sans_position_ouverte_rien_a_lire(
    trader: TestClient, engine: Engine, loss_watch_pass: Pass
) -> None:
    seed_position(engine, exit_price=500)  # une perte realisee est notee a la fermeture, pas ici
    assert loss_watch_pass() == 0


@pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL absent")
def test_plusieurs_passages_en_meme_temps_notent_une_fois(
    three_trader_emails: list[str], loss_watch_pass: Pass
) -> None:
    with ThreadPoolExecutor(4) as pool:
        assert sum(pool.map(lambda _: loss_watch_pass(), range(4))) == 2


def test_run_loss_watch_utilise_la_base_du_service(
    trader: TestClient, engine: Engine, feed: FakeFeed, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_position(engine)
    feed.set_price(BTC, 680)
    monkeypatch.setattr(position_watch, "engine", engine)
    position_watch.run_loss_watch(PriceReader(feed.redis))
    assert account(engine).loss_blocked_until is not None

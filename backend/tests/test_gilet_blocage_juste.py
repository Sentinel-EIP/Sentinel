"""Un blocage par la perte du jour ne se leve qu'a minuit : il ne doit ni manquer, ni etre
note a tort (docs/API.md, 5.2). Capital de 10 000, limite par defaut de 3 % = 300."""

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, select

from app.models import PaperAccount, Position
from app.risk.check import PeriodState, PositionPlan, Side, check_new_position
from app.risk.limits import DEFAULT_RULES
from app.services import portfolio
from tests.gilet_outils import BTC, SAFE, Feed, seed, yesterday

POSITIONS = "/portfolio/positions"


def noted(engine: Engine) -> bool:
    with Session(engine) as s:
        return s.exec(select(PaperAccount.loss_blocked_until)).one() is not None


def rule(client: TestClient) -> dict[str, Any]:
    r = client.get("/risk/rules")
    [found] = [x for x in r.json() if x["kind"] == "max_daily_loss_pct"]
    return dict(found)


# --- Il ne manque pas ---------------------------------------------------------


def test_fermer_a_perte_retient_le_blocage(trader: TestClient, engine: Engine, feed: Feed) -> None:
    # Fermer la perdante (-310), puis la gagnante (+190) : la limite a bien ete touchee,
    # meme si aucune autre page n'a ete ouverte entre les deux.
    feed.price(BTC, 690)
    loser = seed(engine)
    winner = seed(engine, entry_price=500, stop_price=450)
    trader.post(f"{POSITIONS}/{loser}/close")
    trader.post(f"{POSITIONS}/{winner}/close")
    assert rule(trader)["blocking"] is True


def test_la_page_du_compte_retient_ce_qu_elle_affiche(
    trader: TestClient, engine: Engine, feed: Feed
) -> None:
    seed(engine)
    feed.price(BTC, 710)
    assert trader.get("/portfolio/account").json()["today"]["loss_pct"] < 3
    assert not noted(engine)
    feed.price(BTC, 700)
    assert trader.get("/portfolio/account").json()["today"]["loss_pct"] == 3
    feed.price(BTC, 1_000)
    assert rule(trader)["blocking"] is True


def test_fermer_sous_la_limite_ne_retient_rien(
    trader: TestClient, engine: Engine, feed: Feed
) -> None:
    feed.price(BTC, 710)
    assert trader.post(f"{POSITIONS}/{seed(engine)}/close").status_code == 200
    assert not noted(engine)


def test_flux_coupe_la_perte_realisee_suffit(
    trader: TestClient, engine: Engine, feed: Feed
) -> None:
    seed(engine, exit_price=690)
    seed(engine)
    feed.down()
    assert rule(trader)["blocking"] is True
    assert noted(engine)


# --- Il n'est pas note a tort -------------------------------------------------


def test_un_vieux_prix_ne_bloque_pas_la_journee(
    trader: TestClient, engine: Engine, feed: Feed
) -> None:
    seed(engine, opened_at=yesterday())
    feed.price(BTC, 690, age=36_000)
    feed.down()
    # Affiche avec le dernier prix connu, mais rien n'est retenu.
    assert rule(trader)["reached"] is True
    assert not noted(engine)
    feed.up()
    feed.price(BTC, 1_000)
    assert rule(trader)["blocking"] is False
    assert trader.post(POSITIONS, json=SAFE).status_code == 201


@pytest.mark.parametrize("page", ["les limites", "le controle"])
def test_une_fermeture_pendant_la_lecture_ne_compte_pas_double(
    trader: TestClient, engine: Engine, feed: Feed, monkeypatch: pytest.MonkeyPatch, page: str
) -> None:
    # -200 latent. La position se ferme entre la lecture des positions et celle du resultat
    # du jour : -200 latent + -200 realise feraient 4 %, au-dessus de la limite.
    feed.price(BTC, 800)
    pid = seed(engine)
    read = portfolio.list_open_positions
    calls: list[int] = []

    def closes_after_the_first_read(session: Session, user_id: int) -> Any:
        found = [Position.model_validate(p.model_dump()) for p in read(session, user_id)]
        if not calls:
            with Session(engine) as other:
                p = other.exec(select(Position).where(Position.id == pid)).one()
                p.status, p.close_reason, p.exit_price = "closed", "manual", 800
                p.closed_at = p.opened_at + timedelta(milliseconds=1)
                other.add(p)
                other.commit()
        calls.append(1)
        return found

    monkeypatch.setattr(portfolio, "list_open_positions", closes_after_the_first_read)
    if page == "les limites":
        assert rule(trader)["blocking"] is False
    else:
        trader.post("/risk/check", json=SAFE)
    assert len(calls) > 1  # la limite semblait touchee : tout a ete relu
    assert not noted(engine)


def test_une_hausse_de_capital_echue_compte_avant_de_bloquer(
    trader: TestClient, engine: Engine
) -> None:
    # 300 de perte : 3 % de 10 000, mais 0,3 % des 100 000 en vigueur depuis minuit.
    seed(engine, exit_price=700)
    with Session(engine) as s:
        account = s.exec(select(PaperAccount)).one()
        account.pending_capital, account.pending_effective_at = 100_000, yesterday()
        s.add(account)
        s.commit()
    assert rule(trader)["reached"] is False
    pid = seed(engine)
    assert trader.post(f"{POSITIONS}/{pid}/close").status_code == 200
    assert not noted(engine)


# --- Le message ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("realized", "latent", "tomorrow"),
    [(0, -300, True), (0, -299, False), (-300, -299, False), (-100, -300, True)],
)
def test_le_message_previent_quand_minuit_ne_suffira_pas(
    realized: float, latent: float, tomorrow: bool
) -> None:
    periods = PeriodState(day_trade_count=1, day_realized_pnl=realized, unrealized_losses=latent)
    now = yesterday()
    plan = PositionPlan(Side.LONG, 1, 1_000, stop_price=950)
    messages = [
        v.message for v in check_new_position(plan, DEFAULT_RULES, periods, 10_000, now).violations
    ]
    assert any("demain aussi, si vous les gardez" in m for m in messages) is tomorrow

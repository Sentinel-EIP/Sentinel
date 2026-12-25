"""Limite de perte de la semaine, de la base a l'API (#353 ; docs/API.md, 5.1 et 5.2).

Capital de 10 000, limite de 6 % = 600. La limite du jour est mise a 10 % : lance un lundi,
ce qui s'est passe « plus tot dans la semaine » date aussi d'aujourd'hui."""

from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, select

from app.models import PaperAccount, Position, RiskRule, User
from app.risk.limits import LimitKind, period_end, week_start
from tests.conftest import register
from tests.gilet_outils import BTC, SAFE, Feed, declare, error_code, seed

ACCOUNT, POSITIONS = "/portfolio/account", "/portfolio/positions"
RULE = "/risk/rules/max_weekly_loss_pct"


def set_rule(engine: Engine, kind: str, value: float, mode: str = "block") -> None:
    """Une regle deja en vigueur, sans attendre minuit."""
    with Session(engine) as s:
        alice = s.exec(select(User).where(User.email == "alice@example.com")).one()
        assert alice.id is not None
        s.add(RiskRule(user_id=alice.id, kind=kind, value=value, mode=mode))
        s.commit()


@pytest.fixture
def alice(trader: TestClient, engine: Engine) -> TestClient:
    set_rule(engine, "max_daily_loss_pct", 10)
    return trader


def lost(engine: Engine, amount: float, ago: timedelta | None = None, **changes: Any) -> int:
    """Une perte deja prise : au debut de la semaine, ou `ago` avant."""
    closed = week_start(datetime.now(UTC)) + timedelta(milliseconds=1) - (ago or timedelta())
    return seed(engine, exit_price=1_000 - amount, opened_at=closed, closed_at=closed, **changes)


def week_rule(client: TestClient) -> dict[str, Any]:
    [found] = [r for r in client.get("/risk/rules").json() if r["kind"] == "max_weekly_loss_pct"]
    return dict(found)


def next_monday() -> datetime:
    return period_end(LimitKind.WEEKLY_LOSS, datetime.now(UTC))


def noted(engine: Engine) -> tuple[bool, bool]:
    """Blocages retenus : (du jour, de la semaine)."""
    with Session(engine) as s:
        account = s.exec(select(PaperAccount)).one()
        return account.loss_blocked_until is not None, account.weekly_loss_blocked_until is not None


# --- Ce qui compte ------------------------------------------------------------


def test_600_de_perte_cette_semaine_bloquent_jusqu_a_lundi(
    alice: TestClient, engine: Engine
) -> None:
    lost(engine, 250)
    lost(engine, 350)
    r = alice.post(POSITIONS, json=SAFE | {"acknowledge_warnings": True})
    assert error_code(r) == (409, "risk_blocked")
    [violation] = r.json()["error"]["details"]["violations"]
    assert violation["kind"] == "max_weekly_loss_pct"
    assert datetime.fromisoformat(violation["unblocks_at"]) == next_monday()
    rule = week_rule(alice)
    assert (rule["value"], rule["reached"], rule["blocking"]) == (6, True, True)
    assert datetime.fromisoformat(rule["blocked_until"]) == next_monday()


def test_la_perte_de_la_semaine_derniere_ne_compte_pas(alice: TestClient, engine: Engine) -> None:
    lost(engine, 900, ago=timedelta(seconds=1))
    assert week_rule(alice)["reached"] is False
    assert alice.post(POSITIONS, json=SAFE).status_code == 201


def test_une_position_d_avant_fermee_cette_semaine_compte_en_entier(
    alice: TestClient, engine: Engine
) -> None:
    now = datetime.now(UTC)
    seed(engine, exit_price=400, opened_at=now - timedelta(days=30), closed_at=now)
    assert week_rule(alice)["blocking"] is True


def test_le_compte_montre_la_perte_de_la_semaine_avant_le_blocage(
    alice: TestClient, engine: Engine, feed: Feed
) -> None:
    lost(engine, 300)
    seed(engine)
    feed.price(BTC, 900)  # 100 de perte en cours
    week = alice.get(ACCOUNT).json()["week"]
    assert week["loss_pct"] == pytest.approx(4)
    monday = date.fromisoformat(week["start"])
    today = date.fromisoformat(alice.get(ACCOUNT).json()["today"]["date"])
    assert (monday.weekday(), (today - monday).days) == (0, today.weekday())


# --- Le blocage tient jusqu'a lundi -------------------------------------------


@pytest.mark.parametrize("seen_by", ["le compte", "les limites", "le controle", "la fermeture"])
def test_le_blocage_tient_quand_le_prix_remonte(
    alice: TestClient, engine: Engine, feed: Feed, seen_by: str
) -> None:
    pid = seed(engine)
    feed.price(BTC, 390)  # -610
    if seen_by == "le compte":
        alice.get(ACCOUNT)
    elif seen_by == "les limites":
        week_rule(alice)
    elif seen_by == "le controle":
        alice.post("/risk/check", json=SAFE | {"stop_price": 380})
    else:
        assert alice.post(f"{POSITIONS}/{pid}/close").status_code == 200
        seed(engine, entry_price=200, stop_price=100, exit_price=1_000)  # un gros gain ensuite
    assert noted(engine) == (False, True)
    feed.price(BTC, 1_000)
    assert week_rule(alice)["blocking"] is True
    assert error_code(alice.post(POSITIONS, json=SAFE)) == (409, "risk_blocked")


def test_lundi_le_blocage_se_leve(alice: TestClient, engine: Engine) -> None:
    pid = lost(engine, 600)
    assert week_rule(alice)["blocking"] is True
    with Session(engine) as s:  # lundi est passe : la perte date de la semaine d'avant
        account = s.exec(select(PaperAccount)).one()
        account.weekly_loss_blocked_until = datetime.now(UTC) - timedelta(seconds=1)
        position = s.get(Position, pid)
        assert position is not None
        position.opened_at = position.closed_at = datetime.now(UTC) - timedelta(days=8)
        s.commit()
    assert week_rule(alice)["blocking"] is False
    assert alice.post(POSITIONS, json=SAFE).status_code == 201


def test_une_sortie_reste_possible(alice: TestClient, engine: Engine) -> None:
    lost(engine, 700)
    pid = seed(engine)
    assert week_rule(alice)["blocking"] is True
    assert alice.post(f"{POSITIONS}/{pid}/close").status_code == 200


def test_en_mode_avertir_rien_n_est_retenu(alice: TestClient, engine: Engine, feed: Feed) -> None:
    set_rule(engine, "max_weekly_loss_pct", 6, "warn")
    seed(engine)
    feed.price(BTC, 390)
    assert (week_rule(alice)["reached"], week_rule(alice)["blocking"]) == (True, False)
    assert noted(engine) == (False, False)
    feed.price(BTC, 1_000)
    assert week_rule(alice)["reached"] is False


def test_le_jour_et_la_semaine_se_notent_separement(trader: TestClient, engine: Engine) -> None:
    lost(engine, 100)
    seed(engine, exit_price=690)  # 3,1 % aujourd'hui, 4,1 % cette semaine
    trader.get(ACCOUNT)
    assert noted(engine) == (True, False)
    seed(engine, exit_price=800)
    trader.get(ACCOUNT)
    assert noted(engine) == (True, True)


def test_le_blocage_d_alice_ne_bloque_pas_bob(alice: TestClient, engine: Engine) -> None:
    lost(engine, 700)
    assert week_rule(alice)["blocking"] is True
    register(alice, engine, "bob@example.com")
    declare(alice)
    assert week_rule(alice)["reached"] is False
    assert alice.post(POSITIONS, json=SAFE).status_code == 201


# --- Regler la limite ---------------------------------------------------------


def test_durcir_sous_sa_perte_bloque_jusqu_a_lundi(
    alice: TestClient, engine: Engine, feed: Feed
) -> None:
    seed(engine)
    feed.price(BTC, 550)  # 4,5 %
    assert alice.put(RULE, json={"value": 4, "mode": "block"}).json()["blocking"] is True
    feed.price(BTC, 1_000)
    assert week_rule(alice)["blocking"] is True


def test_assouplir_attend_lundi_et_ne_leve_rien(alice: TestClient, engine: Engine) -> None:
    lost(engine, 600)
    changed = alice.put(RULE, json={"value": 20, "mode": "warn"}).json()
    assert (changed["value"], changed["mode"], changed["blocking"]) == (6, "block", True)
    assert datetime.fromisoformat(changed["pending"]["effective_at"]) == next_monday()
    assert error_code(alice.post(POSITIONS, json=SAFE)) == (409, "risk_blocked")


@pytest.mark.parametrize("value", [0.5, 6.2, 20.5])
def test_hors_des_bornes(alice: TestClient, value: float) -> None:
    r = alice.put(RULE, json={"value": value, "mode": "block"})
    assert error_code(r) == (422, "validation_error")


@pytest.mark.parametrize("capital", [100_000, 5_000])
def test_changer_de_capital_ne_leve_pas_le_blocage(
    alice: TestClient, engine: Engine, capital: float
) -> None:
    lost(engine, 600)
    assert week_rule(alice)["blocking"] is True
    declare(alice, capital)
    with Session(engine) as s:  # la hausse en attente est echue
        account = s.exec(select(PaperAccount)).one()
        if account.pending_effective_at:
            account.pending_effective_at = datetime.now(UTC) - timedelta(seconds=1)
        s.commit()
    assert alice.get(ACCOUNT).json()["capital"] == capital
    assert week_rule(alice)["blocking"] is True

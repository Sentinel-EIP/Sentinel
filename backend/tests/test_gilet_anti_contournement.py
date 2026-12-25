"""Se debloquer en pleine journee ne doit pas etre possible (docs/API.md, 5.1 et 5.2).

Deux portes fermees : le prix qui remonte un peu, et le capital declare plus haut.
Capital de 10 000, limite de perte du jour par defaut : 3 % = 300."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.models import PaperAccount, RiskRule
from app.risk.limits import next_midnight
from tests.conftest import register
from tests.gilet_outils import BTC, SAFE, Feed, declare, error_code, seed, yesterday

ACCOUNT, POSITIONS = "/portfolio/account", "/portfolio/positions"


def loss_rule(client: TestClient) -> dict[str, Any]:
    rules = client.get("/risk/rules").json()
    [rule] = [r for r in rules if r["kind"] == "max_daily_loss_pct"]
    return dict(rule)


def set_capital(client: TestClient, capital: float) -> dict[str, Any]:
    r = client.put(ACCOUNT, json={"capital": capital})
    assert r.status_code == 200, r.text
    return dict(r.json())


def midnight_passes(engine: Engine) -> None:
    """Ce qui attendait minuit est maintenant echu."""
    past = datetime.now(UTC) - timedelta(seconds=1)
    with Session(engine) as s:
        account = s.exec(select(PaperAccount)).one()
        if account.loss_blocked_until:
            account.loss_blocked_until = past
        if account.pending_effective_at:
            account.pending_effective_at = past
        s.add(account)
        s.commit()


# --- Le blocage tient jusqu'a minuit ------------------------------------------


@pytest.fixture
def losing(trader: TestClient, engine: Engine, feed: Feed) -> TestClient:
    """Une position ouverte a 1 000, au prix de 690 : 310 de perte latente, 3,1 %."""
    seed(engine)
    feed.price(BTC, 690)
    return trader


@pytest.mark.parametrize("seen_by", ["la page des limites", "le controle", "l'ouverture"])
def test_le_blocage_tient_quand_le_prix_remonte(
    losing: TestClient, feed: Feed, seen_by: str
) -> None:
    order = SAFE | {"stop_price": 650}
    if seen_by == "la page des limites":
        assert loss_rule(losing)["blocking"] is True
    elif seen_by == "le controle":
        assert losing.post("/risk/check", json=order).json()["decision"] == "block"
    else:
        assert error_code(losing.post(POSITIONS, json=order)) == (409, "risk_blocked")

    feed.price(BTC, 710)  # 2,9 % : sous la limite, mais le trader l'a touchee
    rule = loss_rule(losing)
    assert (rule["reached"], rule["blocking"]) == (True, True)
    assert datetime.fromisoformat(rule["blocked_until"]) == next_midnight(datetime.now(UTC))
    r = losing.post(POSITIONS, json=order | {"acknowledge_warnings": True})
    assert error_code(r) == (409, "risk_blocked")


def test_le_message_explique_un_blocage_sous_la_limite(losing: TestClient, feed: Feed) -> None:
    loss_rule(losing)
    feed.price(BTC, 710)
    [violation] = losing.post("/risk/check", json=SAFE | {"stop_price": 650}).json()["violations"]
    assert violation["message"] == (
        "Votre perte du jour a touche votre limite de 3 %. Elle est maintenant de 2,9 %, "
        "mais le blocage tient jusqu'a minuit."
    )


def test_le_blocage_se_leve_a_minuit(losing: TestClient, engine: Engine, feed: Feed) -> None:
    loss_rule(losing)
    feed.price(BTC, 710)
    midnight_passes(engine)
    assert loss_rule(losing)["blocking"] is False
    assert losing.post(POSITIONS, json=SAFE | {"stop_price": 650}).status_code == 201


def test_une_sortie_reste_possible_pendant_le_blocage(losing: TestClient) -> None:
    loss_rule(losing)
    [position] = losing.get(POSITIONS).json()
    assert losing.post(f"{POSITIONS}/{position['id']}/close").status_code == 200


def test_fermer_un_gagnant_ne_debloque_pas(losing: TestClient, engine: Engine, feed: Feed) -> None:
    loss_rule(losing)
    winner = seed(engine, entry_price=500, stop_price=450)  # +190 au prix de 690
    losing.post(f"{POSITIONS}/{winner}/close")
    assert loss_rule(losing)["blocking"] is True


def test_en_mode_avertir_rien_n_est_retenu(losing: TestClient, engine: Engine, feed: Feed) -> None:
    """Le trader a choisi d'etre averti : l'avertissement suit la perte du moment."""
    feed.price(BTC, 1_000)
    losing.put("/risk/rules/max_daily_loss_pct", json={"value": 3, "mode": "warn"})
    with Session(engine) as s:
        rule = s.exec(select(RiskRule)).one()
        rule.pending_effective_at = datetime.now(UTC) - timedelta(seconds=1)
        s.add(rule)
        s.commit()
    feed.price(BTC, 690)
    assert (loss_rule(losing)["reached"], loss_rule(losing)["blocking"]) == (True, False)
    feed.price(BTC, 710)
    assert loss_rule(losing)["reached"] is False


def test_sans_avoir_touche_la_limite_rien_n_est_retenu(losing: TestClient, feed: Feed) -> None:
    feed.price(BTC, 710)
    assert loss_rule(losing)["blocking"] is False


def test_durcir_sous_sa_perte_du_moment_bloque_jusqu_a_minuit(
    losing: TestClient, feed: Feed
) -> None:
    feed.price(BTC, 750)  # 2,5 %
    change = {"value": 2, "mode": "block"}
    assert losing.put("/risk/rules/max_daily_loss_pct", json=change).json()["blocking"] is True
    feed.price(BTC, 1_000)
    assert loss_rule(losing)["blocking"] is True


def test_le_blocage_d_alice_ne_bloque_pas_bob(
    losing: TestClient, engine: Engine, feed: Feed
) -> None:
    register(losing, engine, "bob@example.com")
    declare(losing)
    register(losing, engine, "carole@example.com")
    declare(losing)
    seed(engine, "carole@example.com")
    assert loss_rule(losing)["blocking"] is True  # Carole
    with Session(engine) as s:
        blocked = s.exec(select(PaperAccount.loss_blocked_until)).all()
    assert len([b for b in blocked if b is not None]) == 1


# --- La hausse de capital -----------------------------------------------------


def test_sans_avoir_jamais_ouvert_de_position_une_hausse_est_immediate(trader: TestClient) -> None:
    # Le trader corrige sa saisie : aucune limite n'a encore servi.
    account = set_capital(trader, 100_000)
    assert (account["capital"], account["pending"]) == (100_000, None)


def test_une_hausse_avant_le_premier_trade_du_jour_attend_minuit(
    trader: TestClient, engine: Engine
) -> None:
    """Sinon, declarer plus chaque matin elargirait toutes les limites de la journee."""
    seed(engine, exit_price=900, opened_at=yesterday(), closed_at=yesterday())
    account = set_capital(trader, 100_000)
    assert (account["capital"], account["pending"]["capital"]) == (10_000, 100_000)


def test_les_positions_d_un_autre_ne_retardent_pas_ma_hausse(
    trader: TestClient, engine: Engine
) -> None:
    seed(engine, exit_price=900)  # Alice
    register(trader, engine, "bob@example.com")
    declare(trader)
    assert set_capital(trader, 100_000)["capital"] == 100_000


@pytest.mark.parametrize("opened", ["aujourd'hui", "hier"])
def test_apres_un_trade_du_jour_une_hausse_attend_minuit(
    trader: TestClient, engine: Engine, opened: str
) -> None:
    opened_at = yesterday() if opened == "hier" else datetime.now(UTC)
    seed(engine, exit_price=900, opened_at=opened_at)
    account = set_capital(trader, 100_000)
    assert account["capital"] == 10_000
    assert account["pending"]["capital"] == 100_000
    assert account["pending"]["effective_at"].endswith("Z")
    effective = datetime.fromisoformat(account["pending"]["effective_at"])
    assert effective == next_midnight(datetime.now(UTC))
    assert trader.get(ACCOUNT).json()["pending"]["capital"] == 100_000

    midnight_passes(engine)
    account = trader.get(ACCOUNT).json()
    assert (account["capital"], account["pending"]) == (100_000, None)


def test_declarer_plus_de_capital_ne_debloque_pas(trader: TestClient, engine: Engine) -> None:
    seed(engine, exit_price=700)  # -300 = 3 %
    set_capital(trader, 100_000)
    assert error_code(trader.post(POSITIONS, json=SAFE)) == (409, "risk_blocked")


def test_declarer_plus_ne_donne_pas_plus_de_marge_sous_la_limite(
    trader: TestClient, engine: Engine
) -> None:
    seed(engine, exit_price=710)  # 2,9 % : pas encore bloque
    set_capital(trader, 100_000)
    assert trader.get(ACCOUNT).json()["today"]["loss_pct"] == pytest.approx(2.9)
    assert trader.post("/risk/check", json=SAFE).json()["risk_pct"] == pytest.approx(0.5)


def test_une_hausse_echue_sert_au_controle(trader: TestClient, engine: Engine) -> None:
    seed(engine, exit_price=1_000)
    set_capital(trader, 100_000)
    midnight_passes(engine)
    assert trader.post("/risk/check", json=SAFE).json()["risk_pct"] == pytest.approx(0.05)
    # Echue puis suivie d'une nouvelle demande : elle est la base de la suivante.
    account = set_capital(trader, 200_000)
    assert (account["capital"], account["pending"]["capital"]) == (100_000, 200_000)


@pytest.mark.parametrize("capital", [5_000, 10_000])
def test_une_baisse_est_immediate_et_annule_la_hausse(
    trader: TestClient, engine: Engine, capital: float
) -> None:
    seed(engine, exit_price=900)
    set_capital(trader, 100_000)
    account = set_capital(trader, capital)
    assert (account["capital"], account["pending"]) == (capital, None)


def test_la_base_refuse_une_hausse_sans_heure(trader: TestClient, engine: Engine) -> None:
    with Session(engine) as s:
        account = s.exec(select(PaperAccount)).one()
        account.pending_capital = 5
        s.add(account)
        with pytest.raises(IntegrityError):
            s.commit()

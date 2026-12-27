"""GET /risk/behavior : les alertes de comportement du trader connecte (#337, #211)."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import Engine

from app.core.config import Settings, get_settings
from tests.conftest import register
from tests.gilet_outils import ETH, SAFE_ORDER_BODY, seed_position, yesterday


def ago(**delta: float) -> datetime:
    # L'heure de l'appel, pas celle du chargement du fichier : une longue suite de tests
    # ferait sortir une position des 7 jours.
    return datetime.now(UTC) - timedelta(**delta)


def alerts(client: TestClient) -> list[dict[str, Any]]:
    r = client.get("/risk/behavior")
    assert r.status_code == 200, r.text
    found: list[dict[str, Any]] = r.json()["alerts"]
    return found


def seed_usual_trades(engine: Engine, email: str = "alice@example.com", days: float = 3) -> None:
    """Cinq trades de 1 000, fermes sans perte : la taille habituelle."""
    for hour in range(5):
        at = ago(days=days, hours=hour)
        seed_position(engine, email, exit_price=1_000, opened_at=at, closed_at=at)


def test_sans_session(client: TestClient) -> None:
    assert client.get("/risk/behavior").status_code == 401


def test_aucun_trade_aucune_alerte(client: TestClient, logged_in_as_alice: dict[str, str]) -> None:
    # Meme sans capital declare : une page vide, pas une erreur.
    assert client.get("/risk/behavior").json() == {"alerts": []}


def test_un_trader_regulier_n_a_pas_d_alerte(trader: TestClient, engine: Engine) -> None:
    seed_usual_trades(engine)
    seed_position(engine, exit_price=900, opened_at=ago(days=1), closed_at=ago(days=1))
    seed_position(engine, opened_at=ago(days=1) + timedelta(minutes=5))
    assert alerts(trader) == []


def test_revanche_apres_une_perte(trader: TestClient, engine: Engine) -> None:
    seed_usual_trades(engine)
    lost = seed_position(engine, exit_price=900, opened_at=ago(days=2), closed_at=ago(days=1))
    after = ago(days=1) + timedelta(minutes=4)
    revenge = seed_position(engine, quantity=2, opened_at=after)
    [alert] = alerts(trader)
    assert (alert["kind"], alert["severity"]) == ("revenge_trading", "warning")
    assert alert["position_ids"] == [lost, revenge]
    assert alert["evidence"] == {"size_ratio": 2, "minutes_after_loss": 4}
    assert datetime.fromisoformat(alert["at"]) == after


def test_une_vente_perdante_est_aussi_une_perte(trader: TestClient, engine: Engine) -> None:
    # Vendu a 1 000, rachete a 1 100 : une perte, meme si le prix a monte.
    seed_usual_trades(engine)
    seed_position(
        engine, side="short", exit_price=1_100, opened_at=ago(days=1), closed_at=ago(days=1)
    )
    seed_position(engine, quantity=2, opened_at=ago(days=1) + timedelta(minutes=4))
    assert [a["kind"] for a in alerts(trader)] == ["revenge_trading"]


@pytest.mark.parametrize("exit_price", [1_000, 1_100])
def test_apres_un_gain_ou_un_trade_nul_ce_n_est_pas_une_revanche(
    trader: TestClient, engine: Engine, exit_price: float
) -> None:
    seed_usual_trades(engine)
    seed_position(engine, exit_price=exit_price, opened_at=ago(days=1), closed_at=ago(days=1))
    seed_position(engine, quantity=2, opened_at=ago(days=1) + timedelta(minutes=4))
    assert [a["kind"] for a in alerts(trader)] == ["oversized_position"]


def test_la_perte_d_une_position_gardee_des_semaines_compte(
    trader: TestClient, engine: Engine
) -> None:
    seed_usual_trades(engine)
    lost = seed_position(engine, exit_price=900, opened_at=ago(days=60), closed_at=ago(days=1))
    seed_position(engine, quantity=2, opened_at=ago(days=1) + timedelta(minutes=4))
    assert alerts(trader)[0]["position_ids"][0] == lost


def test_la_taille_compare_des_actifs_differents(trader: TestClient, engine: Engine) -> None:
    # 10 ETH a 100 valent 1 BTC a 1 000 : dix fois la quantite, mais la meme taille.
    seed_usual_trades(engine)
    seed_position(
        engine, symbol=ETH, quantity=10, entry_price=100, stop_price=95, opened_at=ago(days=1)
    )
    assert alerts(trader) == []


def test_les_alertes_portent_sur_sept_jours(trader: TestClient, engine: Engine) -> None:
    seed_usual_trades(engine, days=20)
    seed_position(engine, quantity=3, opened_at=ago(days=7, minutes=5))
    recent = seed_position(engine, quantity=3, opened_at=ago(days=6, hours=23))
    # Les trades d'avant servent toujours de reference.
    assert [a["position_ids"] for a in alerts(trader)] == [[recent]]


def test_une_perte_juste_avant_la_periode_compte(trader: TestClient, engine: Engine) -> None:
    seed_usual_trades(engine, days=20)
    lost_at = ago(days=7, minutes=1)
    seed_position(engine, exit_price=900, opened_at=lost_at, closed_at=lost_at)
    seed_position(engine, quantity=2, opened_at=lost_at + timedelta(minutes=5))
    assert [a["kind"] for a in alerts(trader)] == ["revenge_trading"]


def test_surtrading_du_jour_seulement_et_la_plus_recente_d_abord(
    trader: TestClient, engine: Engine
) -> None:
    seed_usual_trades(engine)
    # Hier soir, et non « il y a 24 h » : le jour du changement d'heure en dure 25.
    big = seed_position(engine, quantity=2, opened_at=yesterday())
    trader.put("/risk/rules/max_daily_trades", json={"value": 2, "mode": "block"})
    assert [a["kind"] for a in alerts(trader)] == ["oversized_position"]
    today = [
        trader.post("/portfolio/positions", json=SAFE_ORDER_BODY).json()["id"] for _ in range(2)
    ]
    first, second = alerts(trader)
    assert (first["kind"], first["severity"]) == ("overtrading", "critical")
    assert first["position_ids"] == today
    assert first["evidence"] == {"trades": 2, "limit": 2}
    assert second["position_ids"] == [big]


def test_bob_ne_voit_pas_les_alertes_d_alice(trader: TestClient, engine: Engine) -> None:
    seed_usual_trades(engine)
    lost = seed_position(engine, exit_price=900, opened_at=ago(days=1), closed_at=ago(days=1))
    seed_position(engine, quantity=2, opened_at=ago(days=1) + timedelta(minutes=4))
    assert [a["position_ids"][0] for a in alerts(trader)] == [lost]
    register(trader, engine, "bob@example.com")
    assert alerts(trader) == []
    # Ni son historique, ni ses pertes ne servent a juger Bob.
    seed_position(
        engine, "bob@example.com", quantity=50, opened_at=ago(days=1) + timedelta(minutes=5)
    )
    assert alerts(trader) == []


def test_la_perte_d_alice_ne_fait_pas_une_revanche_de_bob(
    trader: TestClient, engine: Engine
) -> None:
    seed_position(engine, exit_price=900, opened_at=ago(days=1), closed_at=ago(days=1))
    register(trader, engine, "bob@example.com")
    seed_usual_trades(engine, "bob@example.com")
    seed_position(
        engine, "bob@example.com", quantity=2, opened_at=ago(days=1) + timedelta(minutes=4)
    )
    assert [a["kind"] for a in alerts(trader)] == ["oversized_position"]


def test_les_seuils_se_reglent_par_l_environnement(
    trader: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_usual_trades(engine)
    seed_position(engine, quantity=2, opened_at=ago(days=1))
    assert len(alerts(trader)) == 1
    monkeypatch.setattr(get_settings(), "OVERSIZED_SIZE_RATIO", 2.5)
    assert alerts(trader) == []


@pytest.mark.parametrize(
    ("name", "value"),
    [("REVENGE_SIZE_RATIO", "1"), ("OVERSIZED_SIZE_RATIO", "0"), ("REVENGE_WINDOW_MINUTES", "0")],
)
def test_un_seuil_absurde_empeche_de_demarrer(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError, match=name):
        Settings()

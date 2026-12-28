"""Compte simule et positions (docs/API.md, 5.1 et 5.4)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.api.routes import portfolio as portfolio_routes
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


def _open(client: TestClient, **changes: object) -> Any:
    return client.post("/portfolio/positions", json=SAFE_ORDER_BODY | changes)


# --- Le compte ----------------------------------------------------------------


def test_compte_inconnu_tant_que_le_capital_n_est_pas_declare(
    client: TestClient, logged_in_as_alice: dict[str, str], feed: FakeFeed
) -> None:
    assert error_code(client.get("/portfolio/account")) == (404, "not_found")
    assert error_code(_open(client)) == (409, "conflict")


def test_compte_neuf(trader: TestClient) -> None:
    account = trader.get("/portfolio/account").json()
    assert (account["capital"], account["equity"], account["currency"]) == (10_000, 10_000, "USDC")
    assert (account["today"]["trades"], account["today"]["loss_pct"]) == (0, 0)


@pytest.mark.parametrize("capital", [0, -5, 1e12])
def test_capital_hors_bornes_refuse(trader: TestClient, capital: float) -> None:
    r = trader.put("/portfolio/account", json={"capital": capital})
    assert error_code(r) == (422, "validation_error")


def test_le_capital_est_arrondi_comme_en_base(trader: TestClient, engine: Engine) -> None:
    """Un ecart que la base ne garde pas n'est pas une hausse qui attendrait minuit."""
    seed_position(engine, exit_price=1_000)
    account = trader.put("/portfolio/account", json={"capital": 10_000.000000001}).json()
    assert (account["capital"], account["pending"]) == (10_000, None)


def test_changer_de_capital_refuse_position_ouverte(trader: TestClient) -> None:
    pid = _open(trader).json()["id"]
    assert error_code(trader.put("/portfolio/account", json={"capital": 500})) == (409, "conflict")
    trader.post(f"/portfolio/positions/{pid}/close")
    declare_capital(trader, 500)
    assert trader.get("/portfolio/account").json()["capital"] == 500


def test_compte_avec_gains_realises_latents_et_montant_en_jeu(
    trader: TestClient, engine: Engine, feed: FakeFeed
) -> None:
    seed_position(engine, exit_price=1_150)  # +150 realises aujourd'hui
    seed_position(engine, exit_price=900, opened_at=yesterday(), closed_at=yesterday())  # -100 hier
    seed_position(engine, symbol=ETH, side="short", quantity=2, entry_price=95, stop_price=110)
    # Vente a 95, prix a 100 : -10 en latent. Stop a 110 : 10 x 2 = 20 encore en jeu.
    account = trader.get("/portfolio/account").json()
    assert account["realized_pnl"] == pytest.approx(50)
    assert account["unrealized_pnl"] == pytest.approx(-10)
    assert account["equity"] == pytest.approx(10_040)
    assert account["at_stake"] == pytest.approx(20)
    # Aujourd'hui : +150 realises et -10 latents, donc aucune perte ; 2 trades, pas 3.
    assert account["today"]["loss_pct"] == 0
    assert (account["today"]["trades"], account["today"]["open_positions"]) == (2, 1)


def test_sans_stop_toute_la_position_est_en_jeu(trader: TestClient, engine: Engine) -> None:
    seed_position(engine, stop_price=None)
    assert trader.get("/portfolio/account").json()["at_stake"] == pytest.approx(1_000)


def test_jamais_un_faux_compte_sans_prix(
    trader: TestClient, engine: Engine, feed: FakeFeed
) -> None:
    # Le latent d'une position au prix inconnu ne vaut pas zero : l'API le dit.
    seed_position(engine, symbol="SOLUSDC")
    assert error_code(trader.get("/portfolio/account")) == (503, "price_unavailable")
    assert error_code(trader.get("/risk/rules")) == (503, "price_unavailable")


def test_une_position_ouverte_pendant_la_lecture_du_compte(
    trader: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Prise dans un autre onglet, elle n'a pas de prix dans cette lecture : pas de 503."""
    read_prices = portfolio_routes.last_known_prices

    def then_open(*args: Any) -> Any:
        found = read_prices(*args)
        monkeypatch.undo()
        seed_position(engine, symbol=ETH, entry_price=100, stop_price=90)
        return found

    monkeypatch.setattr(portfolio_routes, "last_known_prices", then_open)
    assert trader.get("/portfolio/account").status_code == 200
    assert trader.get("/portfolio/account").json()["today"]["open_positions"] == 1


# --- Ouvrir -------------------------------------------------------------------


def test_ouvrir_au_prix_du_moment(trader: TestClient, feed: FakeFeed) -> None:
    feed.set_price(BTC, 1_010)
    r = _open(trader, target_price=1_200)
    assert r.status_code == 201, r.text
    position = r.json()
    assert (position["entry_price"], position["status"], position["mode"]) == (
        1_010,
        "open",
        "simulation",
    )
    assert (position["pnl"], position["close_reason"], position["exit_price"]) == (0, None, None)
    [listed] = trader.get("/portfolio/positions?status=open").json()
    assert listed["id"] == position["id"]


def test_le_neuvieme_trade_du_jour_est_refuse(trader: TestClient, engine: Engine) -> None:
    for _ in range(8):
        seed_position(engine, exit_price=1_000)  # fermer ne « rend » pas le trade
    r = _open(trader)
    assert error_code(r) == (409, "risk_blocked")
    details = r.json()["error"]["details"]
    assert [v["kind"] for v in details["violations"]] == ["max_daily_trades"]
    assert details["violations"][0]["unblocks_at"] is not None
    assert trader.get("/portfolio/positions?status=open").json() == []


def test_un_blocage_ne_se_passe_pas_outre(trader: TestClient, engine: Engine) -> None:
    seed_position(engine, exit_price=700)  # -300 = 3 % : la limite par defaut
    assert error_code(_open(trader, acknowledge_warnings=True)) == (409, "risk_blocked")


def test_les_trades_et_pertes_d_hier_ne_bloquent_pas_aujourd_hui(
    trader: TestClient, engine: Engine
) -> None:
    # 8 x 50 = 4 % de perte hier : au-dessus de la limite du jour, sous celle de la semaine.
    for _ in range(8):
        seed_position(engine, exit_price=950, opened_at=yesterday(), closed_at=yesterday())
    assert _open(trader).status_code == 201


def test_une_position_perdante_gardee_ouverte_bloque_quand_meme(
    trader: TestClient, engine: Engine
) -> None:
    seed_position(engine, entry_price=1_300)  # achetee 1 300, le prix est a 1 000 : -300 latents
    assert error_code(_open(trader)) == (409, "risk_blocked")


def test_un_avertissement_demande_la_confirmation(trader: TestClient) -> None:
    # Stop a 800 : 200 en jeu = 2 %, limite 1 % en mode avertir.
    r = _open(trader, stop_price=800)
    assert error_code(r) == (409, "risk_warning")
    assert r.json()["error"]["details"]["risk_pct"] == pytest.approx(2)
    assert _open(trader, stop_price=800, acknowledge_warnings=True).status_code == 201


@pytest.mark.parametrize("why", ["flux coupe", "prix de plus de 60 s", "prix inconnu"])
def test_pas_d_ouverture_sur_un_prix_perime(trader: TestClient, feed: FakeFeed, why: str) -> None:
    if why == "flux coupe":
        feed.go_offline()
    elif why == "prix inconnu":
        feed.redis.flushall()
        feed.go_online()
    else:
        feed.set_price(BTC, 1_000, age=61)
    assert error_code(_open(trader)) == (503, "price_unavailable")
    assert trader.get("/risk/checks").json() == []


def test_le_latent_perime_d_une_autre_position_empeche_d_ouvrir(
    trader: TestClient, engine: Engine, feed: FakeFeed
) -> None:
    # La perte du jour en depend : on ne controle pas sur un prix perime.
    seed_position(engine, symbol=ETH, entry_price=100, stop_price=95)
    feed.set_price(ETH, 100, age=61)
    assert error_code(_open(trader)) == (503, "price_unavailable")


def test_actif_non_suivi(trader: TestClient) -> None:
    assert error_code(_open(trader, symbol="DOGEUSDC")) == (404, "not_found")


@pytest.mark.parametrize(
    "wrong",
    [{"quantity": 0}, {"quantity": -1}, {"side": "buy"}, {"stop_price": 0}, {"quantity": 1e30}],
)
def test_demande_invalide(trader: TestClient, wrong: dict[str, object]) -> None:
    assert error_code(_open(trader, **wrong)) == (422, "validation_error")


# --- Fermer -------------------------------------------------------------------


def test_fermer_au_prix_du_moment(trader: TestClient, engine: Engine, feed: FakeFeed) -> None:
    pid = seed_position(engine, quantity=2)
    feed.set_price(BTC, 1_100)
    closed = trader.post(f"/portfolio/positions/{pid}/close").json()
    assert (closed["status"], closed["exit_price"], closed["close_reason"]) == (
        "closed",
        1_100,
        "manual",
    )
    assert closed["pnl"] == pytest.approx(200)
    assert closed["pnl_pct"] == pytest.approx(10)
    assert closed["current_price"] is None


def test_une_vente_gagne_quand_le_prix_baisse(
    trader: TestClient, engine: Engine, feed: FakeFeed
) -> None:
    pid = seed_position(engine, side="short", stop_price=1_050)
    feed.set_price(BTC, 900)
    assert trader.post(f"/portfolio/positions/{pid}/close").json()["pnl"] == pytest.approx(100)
    assert trader.get("/portfolio/account").json()["realized_pnl"] == pytest.approx(100)


def test_une_sortie_n_est_jamais_bloquee(trader: TestClient, engine: Engine) -> None:
    pid = seed_position(engine)
    for _ in range(8):
        seed_position(engine, exit_price=900)  # 9 trades et 8 % de perte : tout est bloque
    assert error_code(_open(trader)) == (409, "risk_blocked")
    assert trader.post(f"/portfolio/positions/{pid}/close").status_code == 200


def test_fermer_deux_fois(trader: TestClient, engine: Engine) -> None:
    pid = seed_position(engine)
    assert trader.post(f"/portfolio/positions/{pid}/close").status_code == 200
    r = trader.post(f"/portfolio/positions/{pid}/close")
    assert error_code(r) == (409, "conflict")


def test_liste_filtree_et_la_plus_recente_d_abord(trader: TestClient, engine: Engine) -> None:
    old = seed_position(engine, exit_price=1_000, opened_at=yesterday())
    first, second = seed_position(engine), seed_position(engine)
    listed = [p["id"] for p in trader.get("/portfolio/positions").json()]
    assert listed == [second, first, old]
    closed = trader.get("/portfolio/positions?status=closed").json()
    assert [p["id"] for p in closed] == [old]
    assert len(trader.get("/portfolio/positions?limit=1").json()) == 1

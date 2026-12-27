"""Details du gilet que rien ne verifiait : trouves le 25/12 en cassant le code expres,
aucun autre test ne voyait la difference (docs/API.md, 5.1 a 5.4)."""

from datetime import UTC, datetime, timedelta

import fakeredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.core.errors import ApiError
from app.feed.latest import PriceReader
from app.risk.check import PeriodState, PositionPlan, Side, check_new_position, reward_risk_ratio
from app.risk.limits import DEFAULT_RULES, Mode, Rule, RuleState, day_start, request_change
from tests.gilet_outils import BTC, SAFE_ORDER_BODY, FakeFeed, error_code, seed_position, yesterday

NOW = datetime(2026, 12, 25, 18, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("now", "start"),
    [
        # Minuit a Paris : 23 h UTC l'hiver, 22 h UTC l'ete.
        (NOW, datetime(2026, 12, 24, 23, tzinfo=UTC)),
        (datetime(2026, 7, 1, 12, tzinfo=UTC), datetime(2026, 6, 30, 22, tzinfo=UTC)),
        # Minuit pile ouvre la nouvelle journee.
        (datetime(2026, 12, 24, 23, tzinfo=UTC), datetime(2026, 12, 24, 23, tzinfo=UTC)),
        # Les deux jours de changement d'heure commencent avec l'ancienne heure.
        (datetime(2027, 3, 28, 12, tzinfo=UTC), datetime(2027, 3, 27, 23, tzinfo=UTC)),
        (datetime(2026, 10, 25, 12, tzinfo=UTC), datetime(2026, 10, 24, 22, tzinfo=UTC)),
    ],
)
def test_la_journee_commence_a_minuit_heure_de_paris(now: datetime, start: datetime) -> None:
    assert day_start(now) == start


def test_baisser_une_limite_en_mode_avertir_la_laisse_en_avertir() -> None:
    # Durcir la valeur ne doit pas passer le trader en mode bloquer sans qu'il l'ait demande.
    state = request_change(RuleState(Rule(2, Mode.WARN)), Rule(1, Mode.WARN), NOW)
    assert state == RuleState(Rule(1, Mode.WARN))


def test_message_de_la_perte_du_jour() -> None:
    plan = PositionPlan(Side.LONG, 1, 1_000, stop_price=950)
    periods = PeriodState(day_trade_count=1, day_realized_pnl=-350, unrealized_losses=0)
    [violation] = check_new_position(plan, DEFAULT_RULES, periods, 10_000, NOW).violations
    assert violation.message == (
        "Votre perte du jour atteint 3,5 % de votre capital, votre limite est 3 %."
    )


def test_le_message_ne_dit_jamais_1_pour_une_limite_de_1() -> None:
    # 100,4 en jeu sur 10 000 : 1,004 %.
    plan = PositionPlan(Side.LONG, 1, 1_000, stop_price=899.6)
    periods = PeriodState(day_trade_count=0, day_realized_pnl=0, unrealized_losses=0)
    [violation] = check_new_position(plan, DEFAULT_RULES, periods, 10_000, NOW).violations
    assert violation.message == (
        "Cette position risque 1,004 % de votre capital, votre limite est 1 %."
    )


def test_un_seuil_presque_exact_est_ramene_au_pas(trader: TestClient) -> None:
    # Garde tel quel, 1.0000000005 laisserait passer 2 trades.
    rule = {"value": 1.0000000005, "mode": "block"}
    assert trader.put("/risk/rules/max_daily_trades", json=rule).json()["value"] == 1


@pytest.mark.parametrize(
    ("stop", "target"), [(1_000, 1_100), (950, 1_000)], ids=["stop au prix", "objectif au prix"]
)
def test_un_stop_ou_un_objectif_au_prix_ne_donne_pas_de_rapport(stop: float, target: float) -> None:
    assert reward_risk_ratio(PositionPlan(Side.LONG, 1, 1_000, stop, target)) is None


def test_un_prix_de_60_secondes_sert_encore_pas_au_dela() -> None:
    redis = fakeredis.FakeRedis()
    FakeFeed(redis).set_price(BTC, 1_000)
    price_reader = PriceReader(redis)
    ts = price_reader.last_known([BTC])[BTC].ts
    assert price_reader.require_current([BTC], ts + timedelta(seconds=60))[BTC].price == 1_000
    with pytest.raises(ApiError):
        price_reader.require_current([BTC], ts + timedelta(seconds=60, milliseconds=1))


def test_une_position_fermee_garde_son_prix_de_sortie(trader: TestClient, engine: Engine) -> None:
    # Une autre position ouverte sur le meme actif : son prix du moment (1 000) ne doit
    # pas s'afficher sur celle qui est fermee.
    closed = seed_position(engine, exit_price=900)
    seed_position(engine)
    shown = {p["id"]: p for p in trader.get("/portfolio/positions").json()}[closed]
    assert (shown["current_price"], shown["pnl"]) == (None, -100)


def test_la_perte_d_une_position_prise_hier_compte_le_jour_ou_on_la_ferme(
    trader: TestClient, engine: Engine
) -> None:
    seed_position(engine, opened_at=yesterday(), exit_price=700)
    today = trader.get("/portfolio/account").json()["today"]
    assert (today["loss_pct"], today["trades"]) == (3, 0)
    assert error_code(trader.post("/portfolio/positions", json=SAFE_ORDER_BODY)) == (
        409,
        "risk_blocked",
    )


def test_stop_depasse_toute_la_position_est_en_jeu(
    trader: TestClient, engine: Engine, feed: FakeFeed
) -> None:
    # Rien ne ferme au stop : une fois le prix dessous, il ne protege plus rien.
    seed_position(engine, quantity=2)
    assert trader.get("/portfolio/account").json()["at_stake"] == 100
    feed.set_price(BTC, 900)
    assert trader.get("/portfolio/account").json()["at_stake"] == 1_800


def test_une_vente_qui_vient_de_s_ouvrir_affiche_zero_pas_moins_zero(trader: TestClient) -> None:
    r = trader.post(
        "/portfolio/positions", json=SAFE_ORDER_BODY | {"side": "short", "stop_price": 1_050}
    )
    assert '"pnl":0.0,"pnl_pct":0.0' in r.text


def test_le_journal_se_limite(trader: TestClient) -> None:
    ids = [trader.post("/portfolio/positions", json=SAFE_ORDER_BODY).json()["id"] for _ in range(2)]
    [last] = trader.get("/risk/checks", params={"limit": 1}).json()
    assert last["position_id"] == ids[1]


@pytest.mark.parametrize(
    ("losses", "message"),
    [(1, "Position au-dela de vos limites"), (400, "Position bloquee par vos limites")],
)
def test_le_refus_dit_s_il_se_confirme(
    trader: TestClient, engine: Engine, losses: float, message: str
) -> None:
    seed_position(engine, exit_price=1_000 - losses)
    r = trader.post("/portfolio/positions", json=SAFE_ORDER_BODY | {"stop_price": 800})
    assert r.json()["error"]["message"] == message

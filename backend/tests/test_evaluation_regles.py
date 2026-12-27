"""Evaluation d'une position : score de risque, points positifs et negatifs, d'apres les
regles donnees par Jules dans #336 (docs/API.md, 5.8). Capital de 10 000, limite de risque
de 1 % par trade : un achat a 1 000 avec un stop a 950 risque 50 par unite."""

from datetime import UTC, datetime

import pytest

from app.risk.check import (
    PeriodState,
    PositionPlan,
    Side,
    check_new_position,
    daily_loss_limit_used,
)
from app.risk.evaluation import Evaluation, Market, average_true_range, evaluate
from app.risk.limits import DEFAULT_RULES, Mode, Rule

NOW = datetime(2026, 12, 25, 18, 0, tzinfo=UTC)
CALM = Market(atr=20, volatility=0)


def assess(
    quantity: float = 1,
    stop: float | None = 950,
    target: float | None = 1_100,
    market: Market | None = CALM,
    loss_share: float = 0,
    side: Side = Side.LONG,
) -> Evaluation:
    plan = PositionPlan(side, quantity, 1_000, stop, target)
    periods = PeriodState(day_trade_count=0, day_realized_pnl=0, unrealized_losses=0)
    check = check_new_position(plan, DEFAULT_RULES, periods, 10_000, NOW)
    distance = None if stop is None else abs(1_000 - stop)
    return evaluate(check, distance, 1.0, loss_share, market)


def codes(result: Evaluation) -> tuple[set[str], set[str]]:
    return {p.code for p in result.pros}, {p.code for p in result.cons}


# --- Le score : 40 (risque) + 25 (stop) + 20 (gain/risque) + 15 (volatilite) ----


@pytest.mark.parametrize(
    ("quantity", "points"), [(0.5, 10), (1, 20), (2, 40), (4, 40)], ids=lambda v: str(v)
)
def test_le_risque_compte_pour_40_points_a_la_limite_du_trader(
    quantity: float, points: int
) -> None:
    # Le reste est parfait : stop loin du bruit, gain de 2 fois le risque, marche calme.
    assert assess(quantity).risk_score == points


def test_un_stop_dans_le_bruit_ajoute_25_points() -> None:
    assert assess(market=Market(atr=51, volatility=0)).risk_score == 20 + 25


@pytest.mark.parametrize(
    ("target", "points"),
    [(1_200, 0), (1_100, 0), (1_075, 10), (1_050, 20), (1_010, 20), (None, 20)],
)
def test_le_gain_vise_compte_pour_20_points(target: float | None, points: int) -> None:
    # 0 point des 2 fois le risque, 20 a 1 fois ou moins, et 20 sans objectif.
    assert assess(target=target).risk_score == 20 + points


@pytest.mark.parametrize(("volatility", "points"), [(0, 0), (0.4, 5), (1.2, 15), (3, 15)])
def test_la_volatilite_compte_pour_15_points(volatility: float, points: int) -> None:
    assert assess(market=Market(atr=20, volatility=volatility)).risk_score == 20 + points


def test_la_pire_position_vaut_100() -> None:
    worst = assess(quantity=20, stop=None, target=None, market=Market(atr=20, volatility=2))
    assert worst.risk_score == 100


def test_sans_donnees_de_marche_aucun_score_n_est_invente() -> None:
    result = assess(market=None)
    assert result.risk_score is None
    # Ce qui ne depend pas du marche reste dit ; rien n'est dit du bruit ni de l'agitation.
    assert codes(result) == ({"risk_within_limit", "has_stop", "good_reward_risk"}, set())


def test_la_fiabilite_n_est_pas_annoncee_tant_qu_elle_n_est_pas_mesuree() -> None:
    result = assess()
    assert (result.reliability, result.confidence) == (None, None)


# --- Les points positifs et negatifs --------------------------------------------


@pytest.mark.parametrize(
    ("quantity", "pro", "con"),
    [(2, "risk_within_limit", None), (2.01, None, "risk_above_limit")],
)
def test_risque_compare_a_la_limite_du_trader(
    quantity: float, pro: str | None, con: str | None
) -> None:
    pros, cons = codes(assess(quantity))
    assert ("risk_within_limit" in pros, "risk_above_limit" in cons) == (bool(pro), bool(con))


@pytest.mark.parametrize("stop", [None, 1_000, 1_050], ids=["absent", "au prix", "mauvais cote"])
def test_un_stop_qui_ne_protege_pas_vaut_pas_de_stop(stop: float | None) -> None:
    pros, cons = codes(assess(stop=stop))
    assert "no_stop" in cons
    assert not {"has_stop", "stop_outside_noise"} & pros
    assert "stop_inside_noise" not in cons


@pytest.mark.parametrize("side", [Side.LONG, Side.SHORT])
@pytest.mark.parametrize(("atr", "noisy"), [(49, False), (50, False), (51, True)])
def test_un_stop_a_moins_d_un_atr_est_dans_le_bruit(side: Side, atr: float, noisy: bool) -> None:
    stop, target = (950, 1_100) if side is Side.LONG else (1_050, 900)
    result = assess(stop=stop, target=target, side=side, market=Market(atr=atr, volatility=0))
    pros, cons = codes(result)
    assert "has_stop" in pros
    assert ("stop_outside_noise" in pros, "stop_inside_noise" in cons) == (not noisy, noisy)


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        (1_100, "good_reward_risk"),  # 2 fois le risque
        (1_099, None),
        (1_050, None),  # 1 fois
        (1_049, "poor_reward_risk"),
        (None, None),  # inconnu : ni bon ni mauvais
    ],
)
def test_gain_vise_par_rapport_au_risque(target: float | None, expected: str | None) -> None:
    pros, cons = codes(assess(target=target))
    found = {c for c in pros | cons if c.endswith("reward_risk")}
    assert found == ({expected} if expected else set())
    assert ("good_reward_risk" in pros) == (expected == "good_reward_risk")


@pytest.mark.parametrize(("volatility", "high"), [(0.79, False), (0.8, True)])
def test_marche_agite_des_80_pour_cent_par_an(volatility: float, high: bool) -> None:
    result = assess(market=Market(atr=20, volatility=volatility))
    assert ("high_volatility" in codes(result)[1]) is high


@pytest.mark.parametrize(("share", "near"), [(0.79, False), (0.8, True), (1, True)])
def test_perte_du_jour_proche_de_la_limite(share: float, near: bool) -> None:
    result = assess(loss_share=share)
    assert ("near_daily_loss_limit" in codes(result)[1]) is near
    # Les quatre criteres du score sont ceux de Jules : la perte du jour n'en est pas un.
    assert result.risk_score == 20


def test_les_messages_donnent_les_chiffres() -> None:
    result = assess(quantity=3.2, target=1_040, market=Market(atr=20, volatility=0.856))
    messages = {p.code: p.message for p in result.pros + result.cons}
    assert messages["risk_above_limit"] == "Risque de 1,6 % du capital, pour une limite de 1 %"
    assert messages["poor_reward_risk"] == "Gain vise de 0,8 fois le risque"
    assert messages["high_volatility"] == "Marche tres agite : volatilite de 86 % par an"


# --- Les mesures ------------------------------------------------------------------


def test_l_atr_est_l_amplitude_moyenne_des_14_dernieres_bougies() -> None:
    old = [(5_000.0, 1.0, 100.0)] * 10  # hors des 14 dernieres : sans effet
    assert average_true_range([*old, *[(110.0, 90.0, 100.0)] * 14]) == 20


def test_l_atr_compte_le_saut_depuis_la_cloture_precedente() -> None:
    # La derniere bougie va de 145 a 150 apres une cloture a 100 : 50 d'amplitude, pas 5.
    candles = [*[(110.0, 90.0, 100.0)] * 14, (150.0, 145.0, 150.0)]
    assert average_true_range(candles) == pytest.approx((13 * 20 + 50) / 14)


def test_pas_d_atr_sans_15_bougies() -> None:
    candles = [(110.0, 90.0, 100.0)] * 15
    assert (average_true_range(candles[1:]), average_true_range(candles)) == (None, 20)


@pytest.mark.parametrize(
    ("loss", "blocked", "share"), [(0, False, 0), (150, False, 0.5), (300, False, 1), (0, True, 1)]
)
def test_part_de_la_limite_de_perte_consommee(loss: float, blocked: bool, share: float) -> None:
    # Limite de 3 % de 10 000. Une limite touchee plus tot aujourd'hui reste atteinte.
    periods = PeriodState(0, -loss, 0, day_loss_already_blocked=blocked)
    assert daily_loss_limit_used(Rule(3, Mode.BLOCK), periods, 10_000) == pytest.approx(share)

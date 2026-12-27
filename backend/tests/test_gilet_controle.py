"""Gilet pare-balles : le controle d'une position avant ouverture (docs/API.md, 5.2 et 5.3).

Chaque test enonce une regle metier du contrat. Capital de 10 000 partout :
1 % du capital = 100.
"""

from datetime import UTC, datetime

import pytest

from app.risk.check import (
    Decision,
    PeriodState,
    PositionPlan,
    Side,
    StopIssue,
    blocked_until,
    check_new_position,
    day_loss_pct,
    position_risk,
    reward_risk_ratio,
)
from app.risk.limits import DEFAULT_RULES, LimitKind, Mode, Rule

CAPITAL = 10_000.0
# 19/12 a 19 h, heure de Paris ; minuit a Paris = 23 h UTC l'hiver.
NOW = datetime(2026, 12, 19, 18, 0, tzinfo=UTC)
MIDNIGHT_PARIS = datetime(2026, 12, 19, 23, 0, tzinfo=UTC)
CALM_DAY = PeriodState(day_trade_count=0, day_realized_pnl=0.0, unrealized_losses=0.0)
# Une position sage : 1 unite a 1 000, stop a 950, 50 en jeu = 0,5 % du capital.
SAFE_PLAN = PositionPlan(Side.LONG, quantity=1, entry_price=1_000, stop_price=950)


def rules(**changes: Rule) -> dict[LimitKind, Rule]:
    merged = dict(DEFAULT_RULES)
    merged.update({LimitKind(k): r for k, r in changes.items()})
    return merged


# --- Le risque d'une position -------------------------------------------------


def test_risque_ecart_entre_entree_et_stop_fois_quantite() -> None:
    risk = position_risk(
        PositionPlan(Side.LONG, quantity=0.05, entry_price=91_000, stop_price=88_000)
    )
    assert risk.amount == pytest.approx(150)
    assert risk.stop_issue is None


def test_risque_d_une_vente_stop_au_dessus() -> None:
    risk = position_risk(PositionPlan(Side.SHORT, quantity=2, entry_price=100, stop_price=110))
    assert risk.amount == pytest.approx(20)
    assert risk.stop_issue is None


def test_sans_stop_toute_la_position_est_a_risque() -> None:
    risk = position_risk(PositionPlan(Side.LONG, quantity=0.1, entry_price=90_000))
    assert risk.amount == pytest.approx(9_000)
    assert risk.stop_issue is StopIssue.MISSING


@pytest.mark.parametrize(
    ("side", "stop"),
    [
        (Side.LONG, 1_000),  # stop egal a l'entree
        (Side.LONG, 1_100),  # achat, stop au-dessus : il ne coupe aucune perte
        (Side.SHORT, 900),  # vente, stop en dessous
    ],
)
def test_stop_du_mauvais_cote_toute_la_position_est_a_risque(side: Side, stop: float) -> None:
    risk = position_risk(PositionPlan(side, quantity=2, entry_price=1_000, stop_price=stop))
    assert risk.amount == pytest.approx(2_000)
    assert risk.stop_issue is StopIssue.WRONG_SIDE


def test_ratio_gain_sur_risque() -> None:
    plan = PositionPlan(Side.LONG, quantity=1, entry_price=100, stop_price=95, target_price=110)
    assert reward_risk_ratio(plan) == pytest.approx(2)
    short = PositionPlan(Side.SHORT, quantity=1, entry_price=100, stop_price=105, target_price=85)
    assert reward_risk_ratio(short) == pytest.approx(3)


@pytest.mark.parametrize(
    "plan",
    [
        PositionPlan(Side.LONG, 1, 100, stop_price=95),  # pas d'objectif
        PositionPlan(Side.LONG, 1, 100, target_price=110),  # pas de stop
        PositionPlan(Side.LONG, 1, 100, stop_price=105, target_price=110),  # stop du mauvais cote
        PositionPlan(Side.LONG, 1, 100, stop_price=95, target_price=90),  # objectif sous l'entree
    ],
)
def test_pas_de_ratio_sans_objectif_ni_stop_valable(plan: PositionPlan) -> None:
    assert reward_risk_ratio(plan) is None


# --- La perte du jour ---------------------------------------------------------


def test_perte_du_jour_compte_le_latent_des_positions_ouvertes() -> None:
    # Decide le 20/12 : garder une position perdante ouverte ne cache pas la perte.
    periods = PeriodState(day_trade_count=1, day_realized_pnl=0.0, unrealized_losses=-300.0)
    assert day_loss_pct(periods, CAPITAL) == pytest.approx(3)


def test_un_gain_latent_n_efface_pas_une_perte_realisee() -> None:
    # 400 perdus aujourd'hui, 200 gagnes « sur le papier » : la perte reste de 4 %.
    periods = PeriodState(day_trade_count=2, day_realized_pnl=-400.0, unrealized_losses=200.0)
    assert day_loss_pct(periods, CAPITAL) == pytest.approx(4)


def test_un_gain_latent_ne_leve_pas_le_blocage() -> None:
    periods = PeriodState(
        day_trade_count=2, day_realized_pnl=-300.0, unrealized_losses=250.0
    )  # limite : 3 %, bloquer
    result = check_new_position(SAFE_PLAN, DEFAULT_RULES, periods, CAPITAL, NOW)
    assert result.decision is Decision.BLOCK


def test_un_gain_realise_compense_une_perte_latente() -> None:
    # Un gain encaisse est acquis : 500 gagnes, 700 perdus en latent = 2 % de perte.
    periods = PeriodState(day_trade_count=2, day_realized_pnl=500.0, unrealized_losses=-700.0)
    assert day_loss_pct(periods, CAPITAL) == pytest.approx(2)


def test_un_jour_en_gain_n_est_pas_une_perte() -> None:
    periods = PeriodState(day_trade_count=2, day_realized_pnl=500.0, unrealized_losses=-100.0)
    assert day_loss_pct(periods, CAPITAL) == 0


def test_un_jour_sans_trade_affiche_zero_pas_moins_zero() -> None:
    assert str(day_loss_pct(CALM_DAY, CAPITAL)) == "0.0"


# --- Le verdict ---------------------------------------------------------------


def test_exemple_de_claude_md_perte_de_3_pct_bloque_si_limite_2_pct_en_bloquer() -> None:
    """« Une perte du jour de 3 % bloque les nouveaux trades si la limite est a 2 %
    et le mode est "bloquer" » (CLAUDE.md, section Tests)."""
    periods = PeriodState(day_trade_count=2, day_realized_pnl=-300.0, unrealized_losses=0.0)
    result = check_new_position(
        SAFE_PLAN, rules(max_daily_loss_pct=Rule(2, Mode.BLOCK)), periods, CAPITAL, NOW
    )
    assert result.decision is Decision.BLOCK
    [violation] = result.violations
    assert violation.kind is LimitKind.DAILY_LOSS
    assert violation.value == pytest.approx(3)
    assert violation.limit == 2


def test_meme_perte_en_mode_avertir_ne_fait_qu_avertir() -> None:
    periods = PeriodState(day_trade_count=2, day_realized_pnl=-300.0, unrealized_losses=0.0)
    result = check_new_position(
        SAFE_PLAN, rules(max_daily_loss_pct=Rule(2, Mode.WARN)), periods, CAPITAL, NOW
    )
    assert result.decision is Decision.WARN


def test_perte_egale_a_la_limite_l_atteint() -> None:
    # 3 % de perte avec une limite a 3 % : atteinte (maquette : perte <= -limite).
    periods = PeriodState(day_trade_count=1, day_realized_pnl=-200.0, unrealized_losses=-100.0)
    assert (
        check_new_position(SAFE_PLAN, DEFAULT_RULES, periods, CAPITAL, NOW).decision
        is Decision.BLOCK
    )


def test_perte_juste_sous_la_limite_laisse_passer() -> None:
    periods = PeriodState(day_trade_count=1, day_realized_pnl=-299.0, unrealized_losses=0.0)
    assert (
        check_new_position(SAFE_PLAN, DEFAULT_RULES, periods, CAPITAL, NOW).decision is Decision.OK
    )


def test_huit_trades_sur_huit_le_neuvieme_est_refuse() -> None:
    periods = PeriodState(day_trade_count=8, day_realized_pnl=0.0, unrealized_losses=0.0)
    result = check_new_position(SAFE_PLAN, DEFAULT_RULES, periods, CAPITAL, NOW)
    assert result.decision is Decision.BLOCK
    assert [v.kind for v in result.violations] == [LimitKind.DAILY_TRADES]
    expected = "Vous avez pris 8 trades aujourd'hui, votre limite est 8."
    assert result.violations[0].message == expected


def test_sept_trades_sur_huit_le_huitieme_passe() -> None:
    periods = PeriodState(day_trade_count=7, day_realized_pnl=0.0, unrealized_losses=0.0)
    assert (
        check_new_position(SAFE_PLAN, DEFAULT_RULES, periods, CAPITAL, NOW).decision is Decision.OK
    )


def test_risque_par_trade_au_dessus_de_la_limite_avertit_par_defaut() -> None:
    # 0,05 BTC, entree 91 234,5, stop 88 000 : 161,7 en jeu = 1,6 % > 1 % (mode avertir).
    plan = PositionPlan(Side.LONG, 0.05, 91_234.5, stop_price=88_000, target_price=98_000)
    result = check_new_position(plan, DEFAULT_RULES, CALM_DAY, CAPITAL, NOW)
    assert result.decision is Decision.WARN
    assert result.amount_at_risk == pytest.approx(161.725)
    assert result.risk_pct == pytest.approx(1.61725)
    [violation] = result.violations
    expected = "Cette position risque 1,62 % de votre capital, votre limite est 1 %."
    assert violation.message == expected


def test_risque_par_trade_en_mode_bloquer_refuse() -> None:
    plan = PositionPlan(Side.LONG, 1, 1_000, stop_price=800)  # 200 en jeu = 2 %
    strict = rules(max_risk_per_trade_pct=Rule(1, Mode.BLOCK))
    result = check_new_position(plan, strict, CALM_DAY, CAPITAL, NOW)
    assert result.decision is Decision.BLOCK


def test_risque_egal_a_la_limite_passe() -> None:
    plan = PositionPlan(Side.LONG, 1, 1_000, stop_price=900)  # 100 en jeu = 1 % pile
    assert check_new_position(plan, DEFAULT_RULES, CALM_DAY, CAPITAL, NOW).decision is Decision.OK


def test_sans_stop_le_risque_par_trade_est_depasse() -> None:
    plan = PositionPlan(Side.LONG, 0.01, 90_000)  # 900 en jeu, toute la position
    result = check_new_position(plan, DEFAULT_RULES, CALM_DAY, CAPITAL, NOW)
    assert result.stop_issue is StopIssue.MISSING
    assert result.decision is Decision.WARN


def test_un_blocage_l_emporte_sur_un_avertissement() -> None:
    plan = PositionPlan(Side.LONG, 1, 1_000, stop_price=800)  # 2 % > 1 % : avertir
    periods = PeriodState(
        day_trade_count=8, day_realized_pnl=0.0, unrealized_losses=0.0
    )  # 8 sur 8 : bloquer
    result = check_new_position(plan, DEFAULT_RULES, periods, CAPITAL, NOW)
    assert result.decision is Decision.BLOCK
    assert {v.kind for v in result.violations} == {LimitKind.RISK_PER_TRADE, LimitKind.DAILY_TRADES}


def test_position_dans_les_clous_ok() -> None:
    result = check_new_position(SAFE_PLAN, DEFAULT_RULES, CALM_DAY, CAPITAL, NOW)
    assert result.decision is Decision.OK
    assert result.violations == ()


def test_capital_nul_refuse() -> None:
    with pytest.raises(ValueError, match="capital"):
        check_new_position(SAFE_PLAN, DEFAULT_RULES, CALM_DAY, 0, NOW)


# --- La fin du blocage --------------------------------------------------------


def test_limite_du_jour_atteinte_en_bloquer_bloque_jusqu_a_minuit_paris() -> None:
    periods = PeriodState(day_trade_count=8, day_realized_pnl=0.0, unrealized_losses=0.0)
    rule = DEFAULT_RULES[LimitKind.DAILY_TRADES]
    assert blocked_until(LimitKind.DAILY_TRADES, rule, periods, CAPITAL, NOW) == MIDNIGHT_PARIS


def test_limite_atteinte_en_avertir_ne_bloque_pas() -> None:
    periods = PeriodState(day_trade_count=8, day_realized_pnl=0.0, unrealized_losses=0.0)
    rule = Rule(8, Mode.WARN)
    assert blocked_until(LimitKind.DAILY_TRADES, rule, periods, CAPITAL, NOW) is None


def test_limite_non_atteinte_ne_bloque_pas() -> None:
    rule = DEFAULT_RULES[LimitKind.DAILY_LOSS]
    assert blocked_until(LimitKind.DAILY_LOSS, rule, CALM_DAY, CAPITAL, NOW) is None


def test_le_risque_par_trade_n_est_pas_une_limite_du_jour() -> None:
    rule = DEFAULT_RULES[LimitKind.RISK_PER_TRADE]
    with pytest.raises(ValueError, match="limite du jour"):
        blocked_until(LimitKind.RISK_PER_TRADE, rule, CALM_DAY, CAPITAL, NOW)


def test_une_limite_du_jour_en_bloquer_donne_l_heure_de_deblocage() -> None:
    # Demande de Jules (#197) : afficher la raison ET l'heure de deblocage.
    periods = PeriodState(day_trade_count=8, day_realized_pnl=0.0, unrealized_losses=0.0)
    [violation] = check_new_position(SAFE_PLAN, DEFAULT_RULES, periods, CAPITAL, NOW).violations
    assert violation.unblocks_at == MIDNIGHT_PARIS


def test_en_mode_avertir_aucune_heure_de_deblocage() -> None:
    periods = PeriodState(day_trade_count=8, day_realized_pnl=0.0, unrealized_losses=0.0)
    warn = rules(max_daily_trades=Rule(8, Mode.WARN))
    [violation] = check_new_position(SAFE_PLAN, warn, periods, CAPITAL, NOW).violations
    assert violation.unblocks_at is None


def test_le_risque_par_trade_bloque_sans_heure_de_deblocage() -> None:
    # Attendre minuit n'y change rien : il faut reduire la position.
    plan = PositionPlan(Side.LONG, 1, 1_000, stop_price=800)  # 2 %
    strict = rules(max_risk_per_trade_pct=Rule(1, Mode.BLOCK))
    [violation] = check_new_position(plan, strict, CALM_DAY, CAPITAL, NOW).violations
    assert violation.mode is Mode.BLOCK
    assert violation.unblocks_at is None

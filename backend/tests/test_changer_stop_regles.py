"""Changer le stop d'une position ouverte, en fonctions pures (#355 ; docs/API.md, 5.4) :
quand le gilet intervient, ce qu'il controle, et quels niveaux ferment la position.

Une unite prise a 1 000 ; capital de 10 000, donc 1 % = 100."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.risk.check import Decision, PeriodState, PositionPlan, Side, StopIssue
from app.risk.exit import ExitReason, exit_reason, level_reached
from app.risk.limits import DEFAULT_RULES, LimitKind, Mode, Rule
from app.risk.stop_change import allows_bigger_loss, check_new_stop
from app.services.amounts import same_amount

LONG, SHORT = Side.LONG, Side.SHORT
STOP, TARGET = ExitReason.STOP_LOSS, ExitReason.TAKE_PROFIT
NOW = datetime(2026, 12, 23, 18, 0, tzinfo=UTC)  # un mercredi
MIDNIGHT = datetime(2026, 12, 23, 23, 0, tzinfo=UTC)
MONDAY = datetime(2026, 12, 27, 23, 0, tzinfo=UTC)
CALM = PeriodState(day_trade_count=1, day_realized_pnl=0, unrealized_losses=0)
DAY_LOST = PeriodState(
    day_trade_count=1, day_realized_pnl=-300, unrealized_losses=0, week_realized_pnl=-300
)
WEEK_LOST = PeriodState(
    day_trade_count=1, day_realized_pnl=0, unrealized_losses=0, week_realized_pnl=-600
)


def held(side: Side, stop: float | None = None, target: float | None = None) -> PositionPlan:
    return PositionPlan(side, 1, 1_000, stop_price=stop, target_price=target)


# --- Quel niveau ferme la position --------------------------------------------


@pytest.mark.parametrize(
    ("position", "price", "expected"),
    [
        # Achat a 1 000, stop remonte a 1 100 : il protege un gain de 100.
        (held(LONG, stop=1_100), 1_100.01, None),
        (held(LONG, stop=1_100), 1_100, STOP),
        (held(LONG, stop=1_100), 900, STOP),
        (held(LONG, stop=1_000), 1_000, STOP),  # au prix d'entree : ni gain ni perte
        # Achat a 1 000 en perte, objectif ramene a 900 : sortir en limitant les degats.
        (held(LONG, target=900), 899.99, None),
        (held(LONG, target=900), 900, TARGET),
        # La vente est le miroir.
        (held(SHORT, stop=900), 899.99, None),
        (held(SHORT, stop=900), 900, STOP),
        (held(SHORT, target=1_100), 1_100.01, None),
        (held(SHORT, target=1_100), 1_100, TARGET),
    ],
)
def test_un_niveau_change_ferme_meme_au_dela_du_prix_d_entree(
    position: PositionPlan, price: float, expected: ExitReason | None
) -> None:
    assert exit_reason(position, price, stop_moved=True, target_moved=True) is expected
    assert exit_reason(position, price) is None  # pose a l'ouverture, il est ignore


@pytest.mark.parametrize("position", [held(LONG, 1_100, 900), held(SHORT, 900, 1_100)])
def test_changer_un_niveau_ne_reveille_pas_l_autre(position: PositionPlan) -> None:
    # Les deux niveaux sont « atteints » a 1 000 : seul celui qui a ete change compte.
    assert exit_reason(position, 1_000) is None
    assert exit_reason(position, 1_000, stop_moved=True) is STOP
    assert exit_reason(position, 1_000, target_moved=True) is TARGET


# --- Quand le gilet intervient ------------------------------------------------


@pytest.mark.parametrize(
    ("side", "stop", "moved", "new_stop", "expected"),
    [
        (LONG, 950, False, 950.01, False),  # resserre
        (LONG, 950, False, 949.99, True),  # eloigne
        (LONG, 950, False, None, True),  # retire
        (LONG, None, False, 1, False),  # ajoute : mieux que rien, si loin soit-il
        (LONG, None, False, 1_100, False),
        (LONG, 1_100, True, 1_050, True),  # le gain protege diminue
        (LONG, 1_100, True, 1_150, False),
        (LONG, 1_000, True, 999.99, True),
        # Ignore depuis l'ouverture, ce stop ne limitait rien : tout autre fait mieux, et le
        # retirer ne change rien.
        (LONG, 1_100, False, 500, False),
        (LONG, 1_000, False, 500, False),
        (LONG, 1_100, False, None, False),
        (SHORT, 1_050, False, 1_049.99, False),
        (SHORT, 1_050, False, 1_050.01, True),
        (SHORT, 1_050, False, None, True),
        (SHORT, None, False, 5_000, False),
        (SHORT, 900, True, 950, True),
        (SHORT, 900, True, 850, False),
        (SHORT, 900, False, 1_500, False),
        (SHORT, 900, False, None, False),
    ],
)
def test_seul_un_stop_eloigne_ou_retire_augmente_la_perte_possible(
    side: Side, stop: float | None, moved: bool, new_stop: float | None, expected: bool
) -> None:
    assert allows_bigger_loss(held(side, stop), moved, new_stop) is expected


SOMETIMES_A_STOP = st.none() | st.floats(min_value=1, max_value=2_000)


@given(
    side=st.sampled_from([LONG, SHORT]),
    first_stop=SOMETIMES_A_STOP,
    periods=st.sampled_from([DAY_LOST, WEEK_LOST]),
    requests=st.lists(st.tuples(st.floats(min_value=1, max_value=2_000), SOMETIMES_A_STOP)),
)
def test_pendant_un_blocage_aucune_suite_de_changements_n_augmente_le_risque(
    side: Side,
    first_stop: float | None,
    periods: PeriodState,
    requests: list[tuple[float, float | None]],
) -> None:
    first = position = held(side, first_stop)
    moved = False
    for price, wanted in requests:
        new = replace(position, stop_price=wanted)
        if wanted is not None and level_reached(side, STOP, wanted, price):
            continue  # refuse : la position se fermerait aussitot
        if allows_bigger_loss(position, moved, wanted):
            decision = check_new_stop(new, DEFAULT_RULES, periods, 10_000, NOW).decision
            if decision is not Decision.OK:
                continue  # refuse par le gilet
        position, moved = new, moved or wanted != position.stop_price
    # La ou le premier stop fermait la position, le dernier la ferme aussi.
    if first_stop is not None and exit_reason(first, first_stop) is STOP:
        assert exit_reason(position, first_stop, stop_moved=moved) is STOP


# --- Ce que le gilet controle -------------------------------------------------


@pytest.mark.parametrize(
    ("side", "stop", "amount", "decision"),
    [
        (LONG, 900, 100, Decision.OK),  # 1 % : egal a la limite, pas au-dela
        (LONG, 899, 101, Decision.WARN),
        (LONG, 1_000, 0, Decision.OK),  # au prix d'entree
        (LONG, 1_100, 0, Decision.OK),  # dans le gain
        (LONG, None, 1_000, Decision.WARN),  # toute la position
        (SHORT, 1_100, 100, Decision.OK),
        (SHORT, 1_101, 101, Decision.WARN),
        (SHORT, 900, 0, Decision.OK),
        (SHORT, None, 1_000, Decision.WARN),
    ],
)
def test_le_risque_se_compte_depuis_le_prix_d_entree(
    side: Side, stop: float | None, amount: float, decision: Decision
) -> None:
    result = check_new_stop(held(side, stop), DEFAULT_RULES, CALM, 10_000, NOW)
    assert (result.amount_at_risk, result.risk_pct) == (amount, amount / 100)
    assert result.decision is decision
    kinds = [v.kind for v in result.violations]
    assert kinds == ([] if decision is Decision.OK else [LimitKind.RISK_PER_TRADE])
    assert result.stop_issue is (StopIssue.MISSING if stop is None else None)


def test_un_blocage_par_le_risque_n_a_pas_d_heure_de_fin() -> None:
    rules = DEFAULT_RULES | {LimitKind.RISK_PER_TRADE: Rule(1, Mode.BLOCK)}
    result = check_new_stop(held(LONG, 850), rules, CALM, 10_000, NOW)
    [violation] = result.violations
    assert (result.decision, violation.unblocks_at) == (Decision.BLOCK, None)
    assert violation.message == (
        "Cette position risque 1,5 % de votre capital, votre limite est 1 %."
    )


@pytest.mark.parametrize(
    ("periods", "kind", "until"),
    [(DAY_LOST, LimitKind.DAILY_LOSS, MIDNIGHT), (WEEK_LOST, LimitKind.WEEKLY_LOSS, MONDAY)],
)
@pytest.mark.parametrize("stop", [940, 1_100])  # meme un stop qui protege encore un gain
def test_une_limite_de_perte_atteinte_empeche_d_eloigner_le_stop(
    periods: PeriodState, kind: LimitKind, until: datetime, stop: float
) -> None:
    result = check_new_stop(held(LONG, stop), DEFAULT_RULES, periods, 10_000, NOW)
    assert result.decision is Decision.BLOCK
    assert [(v.kind, v.unblocks_at) for v in result.violations] == [(kind, until)]
    softer = DEFAULT_RULES | {kind: Rule(DEFAULT_RULES[kind].value, Mode.WARN)}
    result = check_new_stop(held(LONG, stop), softer, periods, 10_000, NOW)
    assert result.decision is Decision.WARN
    assert [(v.kind, v.unblocks_at) for v in result.violations] == [(kind, None)]


def test_ce_n_est_pas_un_nouveau_trade() -> None:
    # 30 trades sur 8, et une position de dix fois le capital : rien de tout cela ne change
    # quand on deplace le stop.
    periods = replace(CALM, day_trade_count=30)
    huge = PositionPlan(LONG, 100, 1_000, stop_price=999)
    assert check_new_stop(huge, DEFAULT_RULES, periods, 10_000, NOW).decision is Decision.OK


@pytest.mark.parametrize("mode", list(Mode))
def test_le_stop_obligatoire_ne_se_retire_pas(mode: Mode) -> None:
    rules = DEFAULT_RULES | {LimitKind.REQUIRE_STOP: Rule(1, mode)}
    small = PositionPlan(LONG, 0.05, 1_000)  # 50 en jeu sans stop : sous la limite de risque
    result = check_new_stop(small, rules, CALM, 10_000, NOW)
    assert result.decision is (Decision.BLOCK if mode is Mode.BLOCK else Decision.WARN)
    assert [v.kind for v in result.violations] == [LimitKind.REQUIRE_STOP]
    for stop in (950, 1_000, 1_100):  # l'eloigner n'est pas le retirer
        moved = replace(small, stop_price=stop)
        assert check_new_stop(moved, rules, CALM, 10_000, NOW).decision is Decision.OK
    assert check_new_stop(small, DEFAULT_RULES, CALM, 10_000, NOW).decision is Decision.OK


# --- Le meme montant, a l'arrondi de la base pres -----------------------------


@pytest.mark.parametrize(
    ("sent", "stored", "same"),
    [
        (950, 950.0, True),
        (0.123456785, 0.12345678, True),  # Python arrondit en ...78, PostgreSQL en ...79
        (0.123456785, 0.12345679, True),
        (49_800.123456789, 49_800.12345679, True),
        (123_456_789.12345679, 123_456_789.123457, True),  # PostgreSQL : 15 chiffres au plus
        (0.00000001, 0.00000002, False),  # la plus petite difference que la base garde
        (0.12345678, 0.12345679, False),
        (49_800.12345678, 49_800.12345679, False),
        (950.01, 950, False),
        (None, None, True),
        (None, 950, False),
        (950, None, False),
    ],
)
def test_le_meme_montant(sent: float | None, stored: float | None, same: bool) -> None:
    assert same_amount(sent, stored) is same

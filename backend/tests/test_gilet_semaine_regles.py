"""Limite de perte de la semaine (#353 ; docs/API.md, 5.2) : les regles, a dates fixes.

Capital de 10 000 : 6 % = 600. Le 25/12/2026 est un vendredi."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.risk.check import (
    Decision,
    PeriodState,
    PositionPlan,
    Side,
    check_new_position,
    week_loss_pct,
)
from app.risk.limits import (
    DEFAULT_RULES,
    LimitKind,
    Mode,
    PendingChange,
    Rule,
    RuleState,
    apply_due_change,
    next_midnight,
    period_end,
    request_change,
    week_start,
)

KIND = LimitKind.WEEKLY_LOSS
FRIDAY = datetime(2026, 12, 25, 18, 0, tzinfo=UTC)
# Minuit a Paris = 23 h UTC l'hiver.
THIS_MONDAY = datetime(2026, 12, 20, 23, tzinfo=UTC)
NEXT_MONDAY = datetime(2026, 12, 27, 23, tzinfo=UTC)
PLAN = PositionPlan(Side.LONG, 1, 1_000, stop_price=950)


def periods(week: float = 0, latent: float = 0, today: float = 0, **more: Any) -> PeriodState:
    return PeriodState(
        day_trade_count=1,
        day_realized_pnl=today,
        unrealized_losses=latent,
        week_realized_pnl=week,
        **more,
    )


def verdict(state: PeriodState, **rules: Rule) -> Any:
    changed = DEFAULT_RULES | {LimitKind(k): r for k, r in rules.items()}
    return check_new_position(PLAN, changed, state, 10_000, FRIDAY)


# --- La semaine, du lundi au dimanche a Paris ---------------------------------


@pytest.mark.parametrize(
    ("now", "start", "end"),
    [
        (FRIDAY, THIS_MONDAY, NEXT_MONDAY),
        # Lundi 0 h pile ouvre la nouvelle semaine, une seconde avant c'est l'ancienne.
        (NEXT_MONDAY, NEXT_MONDAY, NEXT_MONDAY + timedelta(days=7)),
        (NEXT_MONDAY - timedelta(seconds=1), THIS_MONDAY, NEXT_MONDAY),
        # Dimanche 23 h 30 UTC : deja lundi a Paris.
        (
            datetime(2026, 12, 27, 23, 30, tzinfo=UTC),
            NEXT_MONDAY,
            datetime(2027, 1, 3, 23, tzinfo=UTC),
        ),
        # Semaines des changements d'heure : une heure de moins, puis une de plus.
        (
            datetime(2027, 3, 24, 12, tzinfo=UTC),
            datetime(2027, 3, 21, 23, tzinfo=UTC),
            datetime(2027, 3, 28, 22, tzinfo=UTC),
        ),
        (
            datetime(2026, 10, 21, 12, tzinfo=UTC),
            datetime(2026, 10, 18, 22, tzinfo=UTC),
            datetime(2026, 10, 25, 23, tzinfo=UTC),
        ),
    ],
)
def test_debut_et_fin_de_semaine(now: datetime, start: datetime, end: datetime) -> None:
    assert (week_start(now), period_end(KIND, now)) == (start, end)


@given(st.datetimes(datetime(2026, 1, 1), datetime(2030, 1, 1), timezones=st.just(UTC)))  # noqa: DTZ001
def test_maintenant_est_toujours_dans_la_semaine(now: datetime) -> None:
    start, end = week_start(now), period_end(KIND, now)
    assert start <= now < end
    assert timedelta(days=7, hours=-1) <= end - start <= timedelta(days=7, hours=1)
    assert week_start(end) == end  # la fin d'une semaine ouvre la suivante


def test_les_autres_limites_s_arretent_toujours_a_minuit() -> None:
    others = [kind for kind in LimitKind if kind is not KIND]
    assert {period_end(kind, FRIDAY) for kind in others} == {next_midnight(FRIDAY)}


# --- Le calcul et le verdict --------------------------------------------------


@pytest.mark.parametrize(
    ("week", "latent", "expected"),
    [
        (-600, 0, 6),
        (-400, -200, 6),  # les pertes en cours comptent
        (-600, 300, 6),  # un gain en cours n'efface rien
        (500, -700, 2),  # un gain encaisse compense
        (500, -100, 0),
    ],
)
def test_perte_de_la_semaine(week: float, latent: float, expected: float) -> None:
    assert week_loss_pct(periods(week, latent), 10_000) == pytest.approx(expected)


def test_600_de_perte_depuis_lundi_bloquent_jusqu_a_lundi() -> None:
    result = verdict(periods(week=-600))
    assert result.decision is Decision.BLOCK
    [violation] = result.violations
    assert (violation.kind, violation.limit, violation.value) == (KIND, 6, pytest.approx(6))
    assert violation.unblocks_at == NEXT_MONDAY
    assert violation.message == (
        "Votre perte de la semaine atteint 6 % de votre capital, votre limite est 6 %."
    )


def test_599_de_perte_laissent_passer() -> None:
    assert verdict(periods(week=-599)).decision is Decision.OK


def test_en_mode_avertir_aucune_heure_de_deblocage() -> None:
    result = verdict(periods(week=-600), max_weekly_loss_pct=Rule(6, Mode.WARN))
    assert result.decision is Decision.WARN
    assert result.violations[0].unblocks_at is None


def test_jour_et_semaine_atteints_ensemble_chacun_a_son_heure() -> None:
    violations = verdict(periods(week=-650, today=-400)).violations
    assert {v.kind: v.unblocks_at for v in violations} == {
        LimitKind.DAILY_LOSS: next_midnight(FRIDAY),
        KIND: NEXT_MONDAY,
    }


def test_deja_bloque_la_semaine_reste_bloquee_sous_la_limite() -> None:
    [violation] = verdict(periods(week=-200, week_loss_already_blocked=True)).violations
    assert violation.unblocks_at == NEXT_MONDAY
    assert violation.message == (
        "Votre perte de la semaine a touche votre limite de 6 %. Elle est maintenant de 2 %, "
        "mais le blocage tient jusqu'a la fin de la semaine."
    )


@pytest.mark.parametrize(("latent", "again"), [(-600, True), (-599, False)])
def test_le_message_previent_quand_la_semaine_prochaine_sera_bloquee(
    latent: float, again: bool
) -> None:
    violations = verdict(periods(week=-50, latent=latent)).violations
    [message] = [v.message for v in violations if v.kind is KIND]
    assert ("la semaine prochaine aussi, si vous les gardez" in message) is again


@pytest.mark.parametrize(
    ("before", "loss", "said"),
    [(5_000, 6, True), (10_000, 3, False), (None, 3, False)],
)
def test_la_semaine_se_calcule_sur_le_capital_d_avant_la_hausse(
    before: float | None, loss: float, said: bool
) -> None:
    """300 $ de perte et 10 000 de capital en vigueur ; `before` : celui du debut de semaine.
    La limite du jour, elle, suit le capital en vigueur, et son message n'en parle pas."""
    state = periods(week=-300, today=-300, week_capital=before)
    assert week_loss_pct(state, 10_000) == pytest.approx(loss)
    violations = verdict(state, max_weekly_loss_pct=Rule(3, Mode.BLOCK)).violations
    found = {v.kind: (v.value, "Jusqu'a lundi, elle se calcule" in v.message) for v in violations}
    assert found == {
        LimitKind.DAILY_LOSS: (pytest.approx(3), False),
        KIND: (pytest.approx(loss), said),
    }


# --- Durcir tout de suite, assouplir lundi ------------------------------------


def test_assouplir_attend_lundi_pas_minuit() -> None:
    # Sinon on assouplit le soir, et on continue a perdre le lendemain.
    state = request_change(
        RuleState(Rule(6, Mode.BLOCK)), Rule(10, Mode.BLOCK), FRIDAY, LimitKind.WEEKLY_LOSS
    )
    assert state.pending == PendingChange(Rule(10, Mode.BLOCK), NEXT_MONDAY)
    assert apply_due_change(state, next_midnight(FRIDAY)).current == Rule(6, Mode.BLOCK)
    assert apply_due_change(state, NEXT_MONDAY).current == Rule(10, Mode.BLOCK)


def test_durcir_s_applique_tout_de_suite() -> None:
    state = request_change(RuleState(Rule(6, Mode.WARN)), Rule(4, Mode.BLOCK), FRIDAY, KIND)
    assert state == RuleState(Rule(4, Mode.BLOCK))

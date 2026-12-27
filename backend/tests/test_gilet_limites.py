"""Gilet pare-balles : la journee a Paris, les bornes et le garde-fou anti-contournement
(docs/API.md, 5.1 et 5.2). Durcir s'applique tout de suite, assouplir au minuit suivant."""

from datetime import UTC, date, datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.risk.limits import (
    BOUNDS,
    DEFAULT_RULES,
    LimitKind,
    Mode,
    PendingChange,
    Rule,
    RuleState,
    apply_due_change,
    next_midnight,
    paris_date,
    request_change,
)

# 19/12 a 19 h, heure de Paris (hiver, UTC+1) ; minuit a Paris = 23 h UTC.
NOW = datetime(2026, 12, 19, 18, 0, tzinfo=UTC)
MIDNIGHT = datetime(2026, 12, 19, 23, 0, tzinfo=UTC)
LOSS_3_BLOCK = RuleState(Rule(3, Mode.BLOCK))


# --- La journee a Paris -------------------------------------------------------


def test_la_journee_change_a_minuit_heure_de_paris() -> None:
    assert paris_date(datetime(2026, 12, 19, 22, 59, tzinfo=UTC)) == date(2026, 12, 19)
    # 23 h 30 UTC = 0 h 30 a Paris : deja le lendemain.
    assert paris_date(datetime(2026, 12, 19, 23, 30, tzinfo=UTC)) == date(2026, 12, 20)


def test_minuit_l_hiver_a_23h_utc_l_ete_a_22h_utc() -> None:
    assert next_midnight(NOW) == MIDNIGHT
    summer = datetime(2026, 7, 1, 12, tzinfo=UTC)
    assert next_midnight(summer) == datetime(2026, 7, 1, 22, tzinfo=UTC)


def test_minuit_les_jours_de_changement_d_heure() -> None:
    # Passage a l'heure d'ete dans la nuit du 27 au 28 mars 2027.
    assert next_midnight(datetime(2027, 3, 27, 12, tzinfo=UTC)) == datetime(
        2027, 3, 27, 23, tzinfo=UTC
    )
    assert next_midnight(datetime(2027, 3, 28, 12, tzinfo=UTC)) == datetime(
        2027, 3, 28, 22, tzinfo=UTC
    )
    # Retour a l'heure d'hiver dans la nuit du 24 au 25 octobre 2026.
    assert next_midnight(datetime(2026, 10, 25, 12, tzinfo=UTC)) == datetime(
        2026, 10, 25, 23, tzinfo=UTC
    )


def test_le_prochain_minuit_n_est_jamais_maintenant() -> None:
    assert next_midnight(MIDNIGHT) == MIDNIGHT + timedelta(days=1)


def test_une_heure_sans_fuseau_est_refusee() -> None:
    with pytest.raises(ValueError, match="fuseau"):
        paris_date(datetime(2026, 12, 19, 18))  # noqa: DTZ001 : c'est le cas teste


# --- Les bornes de la maquette ------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "value"),
    [
        (LimitKind.RISK_PER_TRADE, 0.5),
        (LimitKind.RISK_PER_TRADE, 5),
        (LimitKind.DAILY_TRADES, 1),
        (LimitKind.DAILY_TRADES, 30),
        (LimitKind.DAILY_LOSS, 1),
        (LimitKind.DAILY_LOSS, 7.5),
    ],
)
def test_valeurs_permises(kind: LimitKind, value: float) -> None:
    assert BOUNDS[kind].accepts(value)


@pytest.mark.parametrize(
    ("kind", "value"),
    [
        (LimitKind.RISK_PER_TRADE, 0),
        (LimitKind.RISK_PER_TRADE, 0.25),  # hors du pas de 0,5
        (LimitKind.RISK_PER_TRADE, 5.5),
        (LimitKind.DAILY_TRADES, 0),
        (LimitKind.DAILY_TRADES, 8.5),  # un nombre de trades est entier
        (LimitKind.DAILY_TRADES, 31),
        (LimitKind.DAILY_LOSS, 0.5),
        (LimitKind.DAILY_LOSS, 10.5),
        (LimitKind.DAILY_LOSS, -3),
    ],
)
def test_valeurs_refusees(kind: LimitKind, value: float) -> None:
    assert not BOUNDS[kind].accepts(value)


def test_les_valeurs_par_defaut_sont_celles_de_la_maquette() -> None:
    assert DEFAULT_RULES == {
        LimitKind.RISK_PER_TRADE: Rule(1, Mode.WARN),
        LimitKind.DAILY_TRADES: Rule(8, Mode.BLOCK),
        LimitKind.DAILY_LOSS: Rule(3, Mode.BLOCK),
        # Absente de la maquette (#353) : deux jours a la limite, et la semaine s'arrete.
        LimitKind.WEEKLY_LOSS: Rule(6, Mode.BLOCK),
        # Absente de la maquette, ajoutee le 25/12 : pas plus que son capital.
        LimitKind.TOTAL_EXPOSURE: Rule(100, Mode.BLOCK),
        # Absente de la maquette, ajoutee le 26/12 (#352) : arretee tant que le trader ne
        # la demande pas.
        LimitKind.REQUIRE_STOP: Rule(0, Mode.BLOCK),
    }
    assert all(BOUNDS[k].accepts(r.value) for k, r in DEFAULT_RULES.items())


# --- Durcir tout de suite, assouplir au minuit suivant ------------------------


def test_baisser_un_seuil_s_applique_tout_de_suite() -> None:
    assert request_change(LOSS_3_BLOCK, Rule(2, Mode.BLOCK), NOW) == RuleState(Rule(2, Mode.BLOCK))


def test_passer_en_bloquer_s_applique_tout_de_suite() -> None:
    state = RuleState(Rule(3, Mode.WARN))
    assert request_change(state, Rule(3, Mode.BLOCK), NOW) == RuleState(Rule(3, Mode.BLOCK))


def test_monter_un_seuil_attend_minuit() -> None:
    state = request_change(LOSS_3_BLOCK, Rule(5, Mode.BLOCK), NOW)
    assert state.current == Rule(3, Mode.BLOCK)
    assert state.pending == PendingChange(Rule(5, Mode.BLOCK), MIDNIGHT)


def test_passer_en_avertir_attend_minuit() -> None:
    state = request_change(LOSS_3_BLOCK, Rule(3, Mode.WARN), NOW)
    assert state.current == Rule(3, Mode.BLOCK)
    assert state.pending == PendingChange(Rule(3, Mode.WARN), MIDNIGHT)


def test_assouplir_attend_minuit_meme_sans_blocage_en_cours() -> None:
    # Le trou de la maquette (PR #44) : assouplir le matin, depasser l'apres-midi.
    morning = datetime(2026, 12, 19, 8, tzinfo=UTC)
    state = request_change(LOSS_3_BLOCK, Rule(10, Mode.WARN), morning)
    afternoon = datetime(2026, 12, 19, 15, tzinfo=UTC)
    assert apply_due_change(state, afternoon).current == Rule(3, Mode.BLOCK)


def test_changement_mixte_durcit_tout_de_suite_et_differe_le_reste() -> None:
    state = request_change(LOSS_3_BLOCK, Rule(2, Mode.WARN), NOW)
    assert state.current == Rule(2, Mode.BLOCK)
    assert state.pending == PendingChange(Rule(2, Mode.WARN), MIDNIGHT)


def test_le_changement_en_attente_s_applique_a_minuit() -> None:
    state = request_change(LOSS_3_BLOCK, Rule(5, Mode.WARN), NOW)
    assert apply_due_change(state, MIDNIGHT - timedelta(seconds=1)).current == Rule(3, Mode.BLOCK)
    assert apply_due_change(state, MIDNIGHT) == RuleState(Rule(5, Mode.WARN))


def test_un_nouveau_changement_remplace_celui_en_attente() -> None:
    state = request_change(LOSS_3_BLOCK, Rule(5, Mode.BLOCK), NOW)
    state = request_change(state, Rule(4, Mode.BLOCK), NOW + timedelta(minutes=5))
    assert state.pending == PendingChange(Rule(4, Mode.BLOCK), MIDNIGHT)


def test_revenir_a_la_regle_en_vigueur_annule_l_attente() -> None:
    state = request_change(LOSS_3_BLOCK, Rule(5, Mode.WARN), NOW)
    assert request_change(state, Rule(3, Mode.BLOCK), NOW) == LOSS_3_BLOCK


def test_le_lendemain_on_repart_de_la_regle_appliquee() -> None:
    state = request_change(LOSS_3_BLOCK, Rule(5, Mode.BLOCK), NOW)
    next_day = MIDNIGHT + timedelta(hours=10)
    # La veille, 5 % attendait minuit ; ce matin il est en vigueur : 4 % est un durcissement.
    assert request_change(state, Rule(4, Mode.BLOCK), next_day) == RuleState(Rule(4, Mode.BLOCK))


# --- Propriete : aucune suite de changements n'assouplit avant minuit -----------

RULES = st.builds(
    Rule,
    value=st.sampled_from([1, 1.5, 2, 3, 5, 7.5, 10]),
    mode=st.sampled_from(list(Mode)),
)
OFFSETS = st.lists(st.integers(min_value=0, max_value=4 * 3600), min_size=1, max_size=12)


def _is_looser(a: Rule, b: Rule) -> bool:
    return a.value > b.value or (a.mode is Mode.WARN and b.mode is Mode.BLOCK)


@given(start=RULES, requests=st.lists(RULES, min_size=1, max_size=12), offsets=OFFSETS)
def test_aucune_suite_de_changements_n_assouplit_avant_minuit(
    start: Rule, requests: list[Rule], offsets: list[int]
) -> None:
    # Entre 19 h et minuit a Paris, le trader change sa regle autant qu'il veut :
    # a aucun moment la regle en vigueur n'est plus souple que celle du debut.
    state = RuleState(start)
    for requested, seconds in zip(requests, sorted(offsets), strict=False):
        now = NOW + timedelta(seconds=seconds)
        state = apply_due_change(request_change(state, requested, now), now)
        assert not _is_looser(state.current, start)

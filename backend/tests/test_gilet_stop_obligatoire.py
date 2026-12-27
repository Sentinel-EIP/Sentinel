"""Stop obligatoire (#352 ; docs/API.md, 5.2) : le trader s'engage a mettre un stop sur
chaque position. Eteint par defaut. Capital de 10 000."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import Engine
from sqlmodel import Session, select

from app.models import RiskRule
from app.risk.check import Decision, PeriodState, PositionPlan, Side, check_new_position
from app.risk.limits import (
    DEFAULT_RULES,
    LimitKind,
    Mode,
    PendingChange,
    Rule,
    RuleState,
    apply_due_change,
    next_midnight,
    request_change,
)
from tests.gilet_outils import SAFE_ORDER_BODY, FakeFeed, error_code, yesterday

KIND = LimitKind.REQUIRE_STOP
NOW = datetime(2026, 12, 25, 18, 0, tzinfo=UTC)
MIDNIGHT = datetime(2026, 12, 25, 23, 0, tzinfo=UTC)
CALM = PeriodState(day_trade_count=0, day_realized_pnl=0, unrealized_losses=0)
OFF, WARN, BLOCK = Rule(0, Mode.BLOCK), Rule(1, Mode.WARN), Rule(1, Mode.BLOCK)
# 0,05 unite a 1 000 : 50 en jeu meme sans stop, 0,5 % du capital. Sous toutes les limites.
SMALL_NO_STOP_BODY = SAFE_ORDER_BODY | {"quantity": 0.05, "stop_price": None}
RULE, POSITIONS = "/risk/rules/require_stop", "/portfolio/positions"


def verdict(side: Side, stop: float | None, rule: Rule) -> Any:
    plan = PositionPlan(side, 0.05, 1_000, stop_price=stop)
    return check_new_position(plan, DEFAULT_RULES | {KIND: rule}, CALM, 10_000, NOW)


# --- La regle -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("side", "stop"),
    [
        (Side.LONG, None),
        (Side.LONG, 1_000),  # egal au prix : il ne limite rien
        (Side.LONG, 1_100),  # du mauvais cote
        (Side.SHORT, None),
        (Side.SHORT, 1_000),
        (Side.SHORT, 900),
    ],
)
def test_sans_stop_valable(side: Side, stop: float | None) -> None:
    assert verdict(side, stop, OFF).decision is Decision.OK
    assert verdict(side, stop, WARN).decision is Decision.WARN
    assert verdict(side, stop, BLOCK).decision is Decision.BLOCK


@pytest.mark.parametrize(("side", "stop"), [(Side.LONG, 950), (Side.SHORT, 1_050)])
def test_avec_un_stop_valable_la_position_passe(side: Side, stop: float) -> None:
    assert verdict(side, stop, BLOCK).decision is Decision.OK


def test_la_raison_dit_quoi_faire_et_n_annonce_pas_d_heure() -> None:
    [missing] = verdict(Side.LONG, None, BLOCK).violations
    assert missing.message == (
        "Vous avez choisi de toujours mettre un stop : cette position n'en a pas."
    )
    # Attendre minuit n'y change rien : il faut mettre un stop.
    assert (missing.kind, missing.limit, missing.value, missing.unblocks_at) == (KIND, 1, 0, None)
    [useless] = verdict(Side.LONG, 1_100, BLOCK).violations
    assert "du mauvais cote du prix" in useless.message


# --- Activer tout de suite, arreter au minuit suivant -------------------------


@pytest.mark.parametrize("wanted", [WARN, BLOCK])
@pytest.mark.parametrize("off_mode", list(Mode))
def test_l_activer_s_applique_tout_de_suite_dans_le_mode_demande(
    wanted: Rule, off_mode: Mode
) -> None:
    # Le mode de la regle eteinte ne compte pas : demander « avertir » ne doit pas bloquer.
    state = request_change(RuleState(Rule(0, off_mode)), wanted, NOW, KIND)
    assert state == RuleState(wanted)


@pytest.mark.parametrize("current", [WARN, BLOCK])
@pytest.mark.parametrize("off_mode", list(Mode))
def test_l_arreter_attend_minuit(current: Rule, off_mode: Mode) -> None:
    off = Rule(0, off_mode)
    state = request_change(RuleState(current), off, NOW, KIND)
    assert state == RuleState(current, PendingChange(off, MIDNIGHT))
    assert apply_due_change(state, MIDNIGHT) == RuleState(off)


def test_changer_de_mode_suit_la_regle_generale() -> None:
    assert request_change(RuleState(WARN), BLOCK, NOW, KIND) == RuleState(BLOCK)
    softer = request_change(RuleState(BLOCK), WARN, NOW, KIND)
    assert softer == RuleState(BLOCK, PendingChange(WARN, MIDNIGHT))


STRICTNESS = {0: 0, (1, Mode.WARN): 1, (1, Mode.BLOCK): 2}
RULES = st.builds(Rule, value=st.sampled_from([0, 1]), mode=st.sampled_from(list(Mode)))


def strictness(rule: Rule) -> int:
    return STRICTNESS[(1, rule.mode)] if rule.value else 0


@given(
    start=RULES,
    requests=st.lists(RULES, min_size=1, max_size=10),
    minutes=st.lists(st.integers(0, 299), min_size=1, max_size=10),
)
def test_aucune_suite_de_changements_ne_l_assouplit_avant_minuit(
    start: Rule, requests: list[Rule], minutes: list[int]
) -> None:
    state, strictest = RuleState(start), strictness(start)
    for requested, minute in zip(requests, sorted(minutes), strict=False):
        now = NOW + timedelta(minutes=minute)
        state = request_change(state, requested, now, KIND)
        assert strictness(state.current) >= strictest
        # Jamais plus strict que ce que le trader a demande ou avait deja.
        strictest = max(strictest, strictness(requested))
        assert strictness(state.current) == strictest


# --- Par l'API ----------------------------------------------------------------


def read_require_stop_rule(client: TestClient) -> dict[str, Any]:
    [found] = [r for r in client.get("/risk/rules").json() if r["kind"] == KIND]
    return dict(found)


def test_eteint_par_defaut_une_petite_position_sans_stop_passe(trader: TestClient) -> None:
    assert (
        read_require_stop_rule(trader)["value"],
        read_require_stop_rule(trader)["blocking"],
    ) == (0, False)
    assert trader.post(POSITIONS, json=SMALL_NO_STOP_BODY).status_code == 201


def test_active_en_mode_bloquer_la_position_sans_stop_est_refusee(trader: TestClient) -> None:
    changed = trader.put(RULE, json={"value": 1, "mode": "block"}).json()
    assert (changed["value"], changed["mode"], changed["pending"]) == (1, "block", None)
    refused = trader.post(POSITIONS, json=SMALL_NO_STOP_BODY | {"acknowledge_warnings": True})
    assert error_code(refused) == (409, "risk_blocked")
    [violation] = refused.json()["error"]["details"]["violations"]
    assert (violation["kind"], violation["unblocks_at"]) == ("require_stop", None)
    [journal] = trader.get("/risk/checks").json()
    assert journal["violations"][0]["kind"] == "require_stop"
    assert trader.post(POSITIONS, json=SMALL_NO_STOP_BODY | {"stop_price": 950}).status_code == 201


@pytest.mark.parametrize(("side", "gap"), [("long", -1e-9), ("short", 1e-9)])
def test_un_stop_que_la_base_arrondit_au_prix_d_entree_n_en_est_pas_un(
    trader: TestClient, side: str, gap: float
) -> None:
    """Enregistre, il vaudrait le prix d'entree : il serait ignore, et rien ne limiterait la
    perte d'une position qui en declare une de zero."""
    trader.put(RULE, json={"value": 1, "mode": "block"})
    order = SAFE_ORDER_BODY | {"side": side, "stop_price": 1_000 + gap}
    check = trader.post("/risk/check", json=order).json()
    assert (check["stop_issue"], check["amount_at_risk"]) == ("wrong_side", 1_000)
    assert error_code(trader.post(POSITIONS, json=order)) == (409, "risk_blocked")
    # A la huitieme decimale, la base garde l'ecart : c'est un vrai stop, tres serre.
    kept = trader.post(POSITIONS, json=order | {"stop_price": 1_000 + gap * 10})
    assert (kept.status_code, kept.json()["stop_price"]) == (201, 1_000 + gap * 10)


def test_active_en_mode_avertir_le_trader_peut_confirmer(trader: TestClient) -> None:
    changed = trader.put(RULE, json={"value": 1, "mode": "warn"}).json()
    assert (changed["value"], changed["mode"], changed["pending"]) == (1, "warn", None)
    assert error_code(trader.post(POSITIONS, json=SMALL_NO_STOP_BODY)) == (409, "risk_warning")
    confirmed = trader.post(POSITIONS, json=SMALL_NO_STOP_BODY | {"acknowledge_warnings": True})
    assert confirmed.status_code == 201


def test_l_arreter_ne_sert_a_rien_avant_minuit(trader: TestClient, engine: Engine) -> None:
    trader.put(RULE, json={"value": 1, "mode": "block"})
    pending = trader.put(RULE, json={"value": 0, "mode": "block"}).json()["pending"]
    assert pending["value"] == 0
    assert datetime.fromisoformat(pending["effective_at"]) == next_midnight(datetime.now(UTC))
    assert error_code(trader.post(POSITIONS, json=SMALL_NO_STOP_BODY)) == (409, "risk_blocked")
    with Session(engine) as s:  # minuit passe
        row = s.exec(select(RiskRule)).one()
        row.pending_effective_at = yesterday()
        s.commit()
    assert trader.post(POSITIONS, json=SMALL_NO_STOP_BODY).status_code == 201


@pytest.mark.parametrize("value", [-1, 0.5, 2])
def test_seulement_oui_ou_non(trader: TestClient, value: float) -> None:
    r = trader.put(RULE, json={"value": value, "mode": "block"})
    assert error_code(r) == (422, "validation_error")


def test_fermer_une_position_sans_stop_reste_possible(trader: TestClient, feed: FakeFeed) -> None:
    pid = trader.post(POSITIONS, json=SMALL_NO_STOP_BODY).json()["id"]
    trader.put(RULE, json={"value": 1, "mode": "block"})
    assert trader.post(f"{POSITIONS}/{pid}/close").status_code == 200

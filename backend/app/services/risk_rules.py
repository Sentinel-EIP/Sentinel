"""Les limites du trader en base (table risk_rules) ; leurs regles sont dans app.risk.limits."""

from collections.abc import Collection
from datetime import datetime

from sqlmodel import Session, col, select

from app.models import RiskRule
from app.models.base import as_utc
from app.risk.limits import (
    DEFAULT_RULES,
    LimitKind,
    Mode,
    PendingChange,
    Rule,
    RuleState,
    apply_due_change,
    request_change,
)


def _to_state(row: RiskRule) -> RuleState:
    pending = None
    if (
        row.pending_value is not None
        and row.pending_mode is not None
        and row.pending_effective_at is not None
    ):
        pending = PendingChange(
            Rule(row.pending_value, Mode(row.pending_mode)), as_utc(row.pending_effective_at)
        )
    return RuleState(Rule(row.value, Mode(row.mode)), pending)


def rule_states_by_user(
    session: Session, user_ids: Collection[int], now: datetime
) -> dict[int, dict[LimitKind, RuleState]]:
    """Les limites en vigueur de ces traders, en une seule requete : reglees par le trader,
    sinon celles par defaut. Un assouplissement dont l'heure est passee s'applique ici, sans
    attendre d'ecriture."""
    query = select(RiskRule).where(col(RiskRule.user_id).in_(user_ids))
    rows = {(row.user_id, row.kind): _to_state(row) for row in session.exec(query)}
    return {
        uid: {
            kind: apply_due_change(rows.get((uid, kind.value), RuleState(DEFAULT_RULES[kind])), now)
            for kind in LimitKind
        }
        for uid in user_ids
    }


def rule_states(session: Session, user_id: int, now: datetime) -> dict[LimitKind, RuleState]:
    return rule_states_by_user(session, [user_id], now)[user_id]


def current_rules(session: Session, user_id: int, now: datetime) -> dict[LimitKind, Rule]:
    """Les limites en vigueur, sans leurs changements en attente."""
    return {kind: state.current for kind, state in rule_states(session, user_id, now).items()}


def change_rule(
    session: Session, user_id: int, kind: LimitKind, requested: Rule, now: datetime
) -> RuleState:
    """Enregistre la demande : durcir tout de suite, assouplir a la fin de la periode.
    La transaction est validee par l'appelant, qui a verrouille le compte (lock_user)."""
    row = session.get(RiskRule, (user_id, kind.value))
    state = _to_state(row) if row else RuleState(DEFAULT_RULES[kind])
    state = request_change(state, requested, now, kind)
    if row is None:
        row = RiskRule(user_id=user_id, kind=kind.value, value=0, mode="")
    row.value, row.mode = state.current.value, state.current.mode.value
    pending = state.pending
    row.pending_value = pending.rule.value if pending else None
    row.pending_mode = pending.rule.mode.value if pending else None
    row.pending_effective_at = pending.effective_at if pending else None
    session.add(row)
    return state

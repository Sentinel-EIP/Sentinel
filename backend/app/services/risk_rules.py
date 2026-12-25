"""Les limites du trader en base (table risk_rules) ; leurs regles sont dans app.risk.limits."""

from datetime import datetime

from sqlmodel import Session

from app.models import RiskRule
from app.models.base import as_utc
from app.risk.limits import (
    DEFAULT_RULES,
    LimitKind,
    Mode,
    PendingChange,
    Rule,
    RuleState,
    apply_due,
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


def _read(session: Session, user_id: int, kind: LimitKind) -> tuple[RiskRule | None, RuleState]:
    row = session.get(RiskRule, (user_id, kind.value))
    return row, _to_state(row) if row else RuleState(DEFAULT_RULES[kind])


def rule_states(session: Session, user_id: int, now: datetime) -> dict[LimitKind, RuleState]:
    """Les limites en vigueur : reglees par le trader, sinon celles par defaut.
    Un assouplissement dont l'heure est passee s'applique ici, sans attendre d'ecriture."""
    return {kind: apply_due(_read(session, user_id, kind)[1], now) for kind in LimitKind}


def current_rules(session: Session, user_id: int, now: datetime) -> dict[LimitKind, Rule]:
    """Les limites en vigueur, sans leurs changements en attente."""
    return {kind: state.current for kind, state in rule_states(session, user_id, now).items()}


def change_rule(
    session: Session, user_id: int, kind: LimitKind, requested: Rule, now: datetime
) -> RuleState:
    """Enregistre la demande : durcir tout de suite, assouplir a la fin de la periode.
    La transaction est validee par l'appelant, qui a verrouille le compte (lock_user)."""
    row, state = _read(session, user_id, kind)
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

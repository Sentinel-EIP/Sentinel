"""Analyse du comportement du trader (docs/API.md, 5.7)."""

from datetime import UTC, datetime

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import CurrentUser, SessionDep, user_id_of
from app.risk.behavior import BehaviorKind, Severity
from app.services.behavior import behavior_alerts

router = APIRouter(prefix="/risk", tags=["gilet"])


class BehaviorAlertOut(BaseModel):
    kind: BehaviorKind
    severity: Severity
    at: datetime
    position_ids: list[int]
    evidence: dict[str, float]  # les chiffres qui ont declenche l'alerte
    message: str


class BehaviorOut(BaseModel):
    alerts: list[BehaviorAlertOut]


@router.get("/behavior", response_model=BehaviorOut)
def behavior(user: CurrentUser, session: SessionDep) -> BehaviorOut:
    """Surtrading, trading de revanche et positions trop grosses des 7 derniers jours,
    l'alerte la plus recente d'abord."""
    alerts = behavior_alerts(session, user_id_of(user), datetime.now(UTC))
    return BehaviorOut(
        alerts=[BehaviorAlertOut.model_validate(a, from_attributes=True) for a in alerts]
    )

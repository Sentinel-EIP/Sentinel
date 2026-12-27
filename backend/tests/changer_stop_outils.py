"""Outils des tests qui changent le stop ou l'objectif d'une position ouverte (#355)."""

from typing import Any

from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine
from sqlmodel import Session, col, select

from app.models import PositionChange, RiskRule, User

POSITIONS = "/portfolio/positions"
WARNING, BLOCKED = (409, "risk_warning"), (409, "risk_blocked")
INVALID, NO_PRICE = (422, "validation_error"), (503, "price_unavailable")
Trace = tuple[float | None, float | None, float | None, float | None]


def request_level_change(client: TestClient, position_id: int, **body: Any) -> Response:
    return client.patch(f"{POSITIONS}/{position_id}", json=body)


def levels(client: TestClient, position_id: int) -> tuple[float | None, float | None]:
    """Le stop et l'objectif en place."""
    [found] = [p for p in client.get(POSITIONS).json() if p["id"] == position_id]
    return found["stop_price"], found["target_price"]


def traces(engine: Engine, position_id: int) -> list[Trace]:
    """Chaque changement garde : ancien et nouveau stop, ancien et nouvel objectif."""
    query = select(PositionChange).where(PositionChange.position_id == position_id)
    with Session(engine) as s:
        return [
            (c.old_stop_price, c.new_stop_price, c.old_target_price, c.new_target_price)
            for c in s.exec(query.order_by(col(PositionChange.id)))
        ]


def set_rule(engine: Engine, kind: str, value: float, mode: str = "block") -> None:
    """Une regle d'Alice deja en vigueur, sans attendre minuit."""
    with Session(engine) as s:
        uid = s.exec(select(User.id).where(User.email == "alice@example.com")).one()
        assert uid is not None
        s.add(RiskRule(user_id=uid, kind=kind, value=value, mode=mode))
        s.commit()

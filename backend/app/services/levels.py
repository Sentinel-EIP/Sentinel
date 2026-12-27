"""Les positions et leurs niveaux, stop et objectif (docs/API.md, 5.4).

Un niveau change depuis l'ouverture ne se juge pas comme un niveau d'origine
(app.risk.exit) : chaque position est donc lue avec ce qui a change, dans la meme requete."""

from dataclasses import dataclass
from typing import Any

from sqlalchemy import ColumnElement, Exists, exists
from sqlmodel import Session, col, select

from app.models import Position, PositionChange
from app.risk.check import PositionPlan, Side
from app.risk.exit import ExitReason, active_stop, active_target, exit_reason
from app.services.amounts import same_amount


@dataclass(frozen=True)
class PositionLevels:
    """Une position, et lesquels de ses niveaux ont ete changes depuis l'ouverture."""

    position: Position
    stop_moved: bool
    target_moved: bool

    @property
    def plan(self) -> PositionPlan:
        p = self.position
        return PositionPlan(Side(p.side), p.quantity, p.entry_price, p.stop_price, p.target_price)

    @property
    def active(self) -> dict[str, float | None]:
        """Les niveaux qui fermeront vraiment la position : None pour un niveau ignore."""
        return {
            "stop_price": active_stop(self.plan, self.stop_moved),
            "target_price": active_target(self.plan, self.target_moved),
        }

    def in_place(self, field: str, level: float | None) -> bool:
        """Un niveau ignore depuis l'ouverture n'est pas en place : un trader qui le renvoie
        veut etre protege, repondre « rien a changer » le tromperait."""
        return same_amount(level, getattr(self.position, field)) and same_amount(
            level, self.active[field]
        )

    def exit_reason(self, price: float) -> ExitReason | None:
        return exit_reason(self.plan, price, self.stop_moved, self.target_moved)


def _moved(old: Any, new: Any) -> Exists:
    """Ce niveau-la a change au moins une fois. Une ligne de position_changes garde les deux
    niveaux : changer le seul objectif ne rend pas actif un vieux stop ignore."""
    # IS DISTINCT FROM : passer de « pas de stop » (NULL) a un stop est aussi un changement.
    changed = col(old).is_distinct_from(new)
    return (
        exists()
        .where(col(PositionChange.position_id) == col(Position.id), changed)
        .correlate(Position)
    )


def read_position_levels(
    session: Session, *where: ColumnElement[bool] | bool
) -> list[PositionLevels]:
    query = select(
        Position,
        _moved(PositionChange.old_stop_price, PositionChange.new_stop_price),
        _moved(PositionChange.old_target_price, PositionChange.new_target_price),
    )
    found = session.exec(query.where(*where).order_by(col(Position.id)))
    return [PositionLevels(position, stop, target) for position, stop, target in found]

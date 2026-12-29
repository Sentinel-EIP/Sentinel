"""Les donnees d'un compte, a emporter (RGPD, articles 15 et 20).

Le fichier reprend les lignes telles qu'elles sont en base, une liste par table : une
colonne ajoutee est exportee d'office. Une table ajoutee et reliee a un compte, meme par une
autre table, doit entrer dans EXPORTED ou NOT_EXPORTED : tests/test_mes_donnees.py le verifie.
"""

from collections.abc import Callable
from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, inspect
from sqlmodel import Session, SQLModel, col, select

from app.models import (
    AiResult,
    AuditLog,
    Invitation,
    PaperAccount,
    Position,
    PositionChange,
    RiskCheck,
    RiskRule,
    User,
    UserSession,
)
from app.models.base import as_utc

# Les lignes d'un compte, une entree par table exportee. Une table reliee au compte par une
# autre s'ecrit avec un sous-select : col(X.parent_id).in_(select(Parent.id).where(...)).
EXPORTED: dict[type[SQLModel], Callable[[int], ColumnElement[bool]]] = {
    UserSession: lambda uid: col(UserSession.user_id) == uid,
    AuditLog: lambda uid: col(AuditLog.user_id) == uid,
    PaperAccount: lambda uid: col(PaperAccount.user_id) == uid,
    RiskRule: lambda uid: col(RiskRule.user_id) == uid,
    Position: lambda uid: col(Position.user_id) == uid,
    PositionChange: lambda uid: col(PositionChange.user_id) == uid,
    RiskCheck: lambda uid: col(RiskCheck.user_id) == uid,
    AiResult: lambda uid: col(AiResult.requested_by) == uid,
}
# Table liee a un compte, mais absente du fichier : la raison.
NOT_EXPORTED = {
    "password_resets": "que l'empreinte d'un lien et ses dates ; la demande est dans audit_logs",
    "invitations": "liees a l'admin qui invite (emails d'autres personnes) ; celles recues par le "
    "compte sont ajoutees par leur email",
}
# Empreintes : elles ne disent rien au trader, et rien de tel ne sort de la base.
# Proprietaire de la ligne : le meme partout, deja dans `account`.
HIDDEN = {"password_hash", "token_hash", "user_id", "requested_by", "created_by"}


def _fields(row: SQLModel) -> dict[str, Any]:
    values = row.model_dump(exclude=HIDDEN)
    return {k: as_utc(v) if isinstance(v, datetime) else v for k, v in values.items()}


def export(session: Session, user: User, user_id: int) -> dict[str, Any]:
    """Tout ce que Sentinel garde sur ce compte. Aucune limite de nombre : un fichier
    tronque ne repondrait pas a la demande."""
    data: dict[str, Any] = {"account": _fields(user)}
    received = select(Invitation).where(Invitation.email == user.email)
    data["invitations"] = [_fields(row) for row in session.exec(received)]
    for model, belongs_to in EXPORTED.items():
        rows = select(model).where(belongs_to(user_id)).order_by(*inspect(model).primary_key)
        data[str(model.__tablename__)] = [_fields(row) for row in session.exec(rows)]
    return data

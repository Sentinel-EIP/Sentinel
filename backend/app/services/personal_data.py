"""Les donnees d'un compte, a emporter (RGPD, articles 15 et 20).

Le fichier reprend les lignes telles qu'elles sont en base, une liste par table : une
colonne ajoutee est exportee d'office. Une table ajoutee avec une cle vers `users` doit
entrer dans EXPORTED ou dans NOT_EXPORTED : tests/test_mes_donnees.py le verifie.
"""

from datetime import datetime
from typing import Any

from sqlalchemy.orm import InstrumentedAttribute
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

# Colonne qui dit a quel compte la ligne appartient, une par table exportee.
EXPORTED: tuple[InstrumentedAttribute[Any], ...] = tuple(
    col(owner)  # type: ignore[misc]
    for owner in (
        UserSession.user_id,
        AuditLog.user_id,
        PaperAccount.user_id,
        RiskRule.user_id,
        Position.user_id,
        PositionChange.user_id,
        RiskCheck.user_id,
        AiResult.requested_by,
    )
)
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


def export(session: Session, user: User) -> dict[str, Any]:
    """Tout ce que Sentinel garde sur ce compte. Aucune limite de nombre : un fichier
    tronque ne repondrait pas a la demande."""
    data: dict[str, Any] = {"account": _fields(user)}
    received = select(Invitation).where(Invitation.email == user.email)
    data["invitations"] = [_fields(row) for row in session.exec(received)]
    for owner in EXPORTED:
        model = owner.class_
        key = model.__mapper__.primary_key
        rows = session.exec(select(model).where(owner == user.id).order_by(*key))
        data[model.__tablename__] = [_fields(row) for row in rows]
    return data

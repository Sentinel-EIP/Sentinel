"""Journal d'actions des utilisateurs (table audit_logs).

Actions : identifiants en anglais snake_case (login, password_reset...).
"""

from datetime import datetime
from typing import Any

from sqlalchemy import func
from sqlmodel import Session, col, select

from app.models import AuditLog

# L'inscription connecte aussi le nouveau compte.
LOGIN_ACTIONS = ("login", "register")


def record(session: Session, action: str, user_id: int | None = None, **detail: Any) -> None:
    """Ajoute une entree au journal. La transaction est validee par l'appelant."""
    session.add(AuditLog(user_id=user_id, action=action, detail=detail))


def last_logins(session: Session) -> dict[int, datetime]:
    """Derniere connexion de chaque compte."""
    query = (
        select(AuditLog.user_id, func.max(AuditLog.created_at))
        .where(col(AuditLog.action).in_(LOGIN_ACTIONS), col(AuditLog.user_id).is_not(None))
        .group_by(col(AuditLog.user_id))
    )
    return {user_id: ts for user_id, ts in session.exec(query) if user_id is not None}


def counts_since(session: Session, action: str, since: datetime) -> dict[int, int]:
    """Nombre d'actions `action` de chaque compte depuis `since`."""
    query = (
        select(AuditLog.user_id, func.count())
        .where(
            AuditLog.action == action,
            col(AuditLog.user_id).is_not(None),
            col(AuditLog.created_at) >= since,
        )
        .group_by(col(AuditLog.user_id))
    )
    return {user_id: n for user_id, n in session.exec(query) if user_id is not None}

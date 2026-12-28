"""Compte de l'utilisateur connecte : profil, mot de passe, journal d'actions."""

from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlmodel import col, select

from app.api.deps import CurrentUser, SessionDep, open_session_with_cookie
from app.api.routes.auth import Password, UserPublic
from app.core.security import hash_password, verify_password
from app.models import AuditLog, User
from app.services import accounts, audit

router = APIRouter(prefix="/users", tags=["users"])


class Activity(BaseModel):
    action: str
    detail: dict[str, Any]
    created_at: datetime


@router.get("/me", response_model=UserPublic)
def me(user: CurrentUser) -> User:
    return user


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Password


@router.post("/me/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    body: PasswordChange, user: CurrentUser, session: SessionDep, response: Response
) -> None:
    """Change le mot de passe (l'ancien est exige). Ferme toutes les sessions du
    compte, celle-ci comprise, puis en ouvre une nouvelle avec un nouveau cookie :
    un cookie copie avant le changement (poste partage, vol) ne sert plus, et
    l'utilisateur reste connecte."""
    assert user.id is not None  # noqa: S101 - affine le type pour mypy, jamais faux
    if not verify_password(body.current_password, user.password_hash):
        audit.record(session, "password_change_failed", user.id)
        session.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Mot de passe actuel incorrect")
    new_hash = hash_password(body.new_password)
    if not accounts.lock_unchanged(session, user):  # reinitialise ou desactive entre-temps
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session terminee")
    user.password_hash = new_hash
    session.add(user)
    accounts.close_password_resets(session, user.id)
    # Fermer avant d'ouvrir : la suppression en masse emporterait la nouvelle session.
    accounts.close_all_sessions(session, user.id)
    open_session_with_cookie(response, session, user)
    audit.record(session, "password_changed", user.id)
    session.commit()


@router.get("/me/activity", response_model=list[Activity])
def my_activity(
    user: CurrentUser, session: SessionDep, limit: int = Query(50, ge=1, le=500)
) -> list[AuditLog]:
    query = (
        select(AuditLog)
        .where(AuditLog.user_id == user.id)
        .order_by(col(AuditLog.created_at).desc())
        .limit(limit)
    )
    return list(session.exec(query))

"""Dependances communes des routes (session de base, utilisateur connecte) et
ouverture d'une session avec son cookie."""

from typing import Annotated

from fastapi import Depends, HTTPException, Path, Response, status
from fastapi.security import APIKeyCookie
from sqlmodel import Session

from app.core.config import get_settings
from app.db.session import get_session
from app.models import User
from app.services.accounts import open_session, resolve_session

# Seul nom du cookie, lu ici et par /ws/prices, pose par open_session_with_cookie et
# efface par /auth/logout.
SESSION_COOKIE = get_settings().session_cookie

SessionDep = Annotated[Session, Depends(get_session)]
# Identifiant dans une adresse : INTEGER en base. Au-dela, PostgreSQL refuse la
# requete ; sans cette borne, l'API repondait 500 au lieu de 422.
RowId = Annotated[int, Path(le=2**31 - 1, ge=-(2**31))]
# Cookie httpOnly pose par open_session_with_cookie (decrit dans /docs).
_session_cookie = APIKeyCookie(name=SESSION_COOKIE, auto_error=False)
SessionToken = Annotated[str | None, Depends(_session_cookie)]


def get_current_user(session: SessionDep, token: SessionToken) -> User:
    user = resolve_session(session, token) if token else None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentification requise")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def user_id_of(user: User) -> int:
    """L'identifiant du compte connecte, lu en base : jamais absent."""
    assert user.id is not None  # noqa: S101 - affine le type pour mypy, jamais faux
    return user.id


def get_current_admin(user: CurrentUser) -> User:
    if not user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Reserve aux administrateurs")
    return user


CurrentAdmin = Annotated[User, Depends(get_current_admin)]


def open_session_with_cookie(response: Response, session: Session, user: User) -> None:
    """Ouvre une session pour ce compte et pose son cookie : connexion,
    inscription, et nouvelle session apres un changement de mot de passe."""
    settings = get_settings()
    response.set_cookie(
        SESSION_COOKIE,
        open_session(session, user),
        max_age=settings.SESSION_MAX_DAYS * 86400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )


def forget_session_cookie(response: Response) -> None:
    """Demande au navigateur d'oublier son cookie. La session en base est a fermer a part."""
    response.delete_cookie(SESSION_COOKIE, secure=get_settings().cookie_secure, httponly=True)

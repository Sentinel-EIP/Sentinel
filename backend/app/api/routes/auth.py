"""Connexion, deconnexion, inscription sur invitation et mot de passe oublie.

La session vit dans un cookie httpOnly (illisible par le JavaScript), Secure
hors local, SameSite=Lax. Les requetes qui modifient quelque chose doivent en
plus venir de l'application (controle de l'origine, app.core.origin).
"""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, HTTPException, Response, status
from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from app.api.deps import SESSION_COOKIE, SessionDep, SessionToken, open_session_with_cookie
from app.core.config import get_settings
from app.core.security import hash_password, needs_rehash, verify_password
from app.models import User
from app.services import accounts, audit, email

router = APIRouter(prefix="/auth", tags=["auth"])

EMAIL_MAX = 254


def _fits_once_normalized(email: str) -> str:
    # Mettre en minuscules peut allonger un texte (« İ » devient deux caracteres).
    if len(accounts.normalize_email(email)) > EMAIL_MAX:
        raise ValueError("email trop long")
    return email


# Ni caractere de controle (PostgreSQL refuse l'octet nul, un en-tete d'email refuse les
# autres), ni ponctuation d'en-tete : aucune adresse reelle de testeur n'en a. Une adresse
# mal collee (« Bob <bob@example.com> ») recevrait bien l'email, mais creerait un compte
# auquel bob@example.com ne peut pas se connecter.
_NOT_IN_EMAIL = r"@\s\x00-\x1f\x7f\[\]<>(),:;\"\\"
Email = Annotated[
    str,
    Field(
        max_length=EMAIL_MAX,
        pattern=rf"^[^{_NOT_IN_EMAIL}]+@[^{_NOT_IN_EMAIL}]+\.[^{_NOT_IN_EMAIL}.]+$",
        examples=["alice@example.com"],
    ),
    AfterValidator(_fits_once_normalized),
]
# Regle du mot de passe : a l'inscription et a chaque changement seulement.
Password = Field(min_length=12, max_length=128)
Token = Field(min_length=20, max_length=128)


class LoginIn(BaseModel):
    # Longueurs maximales seulement : une saisie qui ne suit pas les regles
    # d'inscription (ou d'anciennes regles) recoit 401 "Identifiants invalides",
    # pas une 422 incomprehensible.
    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class RegisterIn(BaseModel):
    token: str = Token
    password: str = Password


class TokenIn(BaseModel):
    token: str = Token


class ForgotIn(BaseModel):
    email: Email


class ResetIn(BaseModel):
    token: str = Token
    password: str = Password


class UserPublic(BaseModel):
    id: int
    email: str
    is_admin: bool
    created_at: datetime


class InvitationInfo(BaseModel):
    email: str
    expires_at: datetime


class Message(BaseModel):
    message: str


SENT = Message(message="Si un compte existe pour cet email, un lien vient d'etre envoye.")


def replace_session(response: Response, session: Session, user: User, token: str | None) -> None:
    """Ouvre la session de `user` a la place de celle du cookie deja present
    (autre compte, ou connexion repetee). Le navigateur n'en garde qu'une :
    l'ancienne est fermee en base au lieu de rester valide jusqu'a expiration."""
    if token:
        accounts.close_session(session, token)
    open_session_with_cookie(response, session, user)


@router.post("/login", response_model=UserPublic)
def login(body: LoginIn, response: Response, session: SessionDep, token: SessionToken) -> User:
    user = accounts.find_user(session, body.email)
    valid = verify_password(body.password, user.password_hash if user else None)
    # Hash fait avec d'anciens reglages argon2 : refait avec les actuels.
    outdated = user is not None and valid and needs_rehash(user.password_hash)
    new_hash = hash_password(body.password) if outdated else None
    if user is None or not valid or not accounts.lock_unchanged(session, user):
        # Meme reponse que le compte existe ou non.
        known = user is not None and accounts.still_exists(session, user)
        audit.record(session, "login_failed", user.id if user and known else None)
        session.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Identifiants invalides")
    if new_hash is not None:
        user.password_hash = new_hash
        session.add(user)
    replace_session(response, session, user, token)
    audit.record(session, "login", user.id)
    session.commit()
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, session: SessionDep, token: SessionToken) -> None:
    if token:
        accounts.close_session(session, token)
        session.commit()
    response.delete_cookie(SESSION_COOKIE, secure=get_settings().cookie_secure, httponly=True)


@router.post("/invitation", response_model=InvitationInfo)
def check_invitation(body: TokenIn, session: SessionDep) -> InvitationInfo:
    """Email et expiration d'une invitation, pour l'ecran d'inscription."""
    invitation = accounts.find_valid_invitation(session, body.token)
    if invitation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation invalide ou expiree")
    return InvitationInfo(email=invitation.email, expires_at=invitation.expires_at)


@router.post("/register", status_code=status.HTTP_201_CREATED, response_model=UserPublic)
def register(
    body: RegisterIn, response: Response, session: SessionDep, token: SessionToken
) -> User:
    """Cree le compte de l'invitation (email impose par elle), puis connecte.
    Invitation deja utilisee et compte present (formulaire renvoye apres une
    inscription reussie) : 409 comme un compte existant, pas 404."""
    invitation = accounts.find_invitation(session, body.token, lock=True)
    if invitation is None or accounts.invitation_status(invitation) in ("revoked", "expired"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation invalide ou expiree")
    if accounts.find_user(session, invitation.email):
        raise HTTPException(status.HTTP_409_CONFLICT, "Un compte existe deja pour cet email")
    if invitation.used_at is not None:
        # Compte supprime depuis : une invitation ne sert qu'une fois.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation invalide ou expiree")
    user = User(
        email=invitation.email,
        password_hash=hash_password(body.password),
        is_admin=invitation.is_admin,
    )
    session.add(user)
    invitation.used_at = datetime.now(UTC)
    session.add(invitation)
    try:
        session.flush()
    except IntegrityError:
        # Double envoi du formulaire : l'autre requete vient de creer le compte.
        session.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Un compte existe deja pour cet email"
        ) from None
    audit.record(session, "register", user.id, invitation_id=invitation.id)
    replace_session(response, session, user, token)
    session.commit()
    session.refresh(user)
    return user


@router.post("/password/forgot", status_code=status.HTTP_202_ACCEPTED, response_model=Message)
def forgot_password(body: ForgotIn, background: BackgroundTasks, session: SessionDep) -> Message:
    """Envoie un lien si le compte existe (au plus RESET_MAX_PER_HOUR par heure).
    Reponse identique dans tous les cas : elle ne revele pas quels emails ont un
    compte, ni si la limite est atteinte."""
    user = accounts.find_user(session, body.email)
    # Verrou avant de compter : dix demandes au meme instant n'envoient pas dix emails.
    if user is not None and accounts.lock_unchanged(session, user):
        assert user.id is not None  # noqa: S101 - affine le type pour mypy, jamais faux
        if accounts.reset_limit_reached(session, user.id):
            return SENT
        _, token = accounts.create_password_reset(session, user)
        audit.record(session, "password_reset_requested", user.id)
        session.commit()
        minutes = get_settings().PASSWORD_RESET_MINUTES
        background.add_task(
            email.send_password_reset, user.email, accounts.link("mot-de-passe", token), minutes
        )
    return SENT


@router.post("/password/reset", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(body: ResetIn, session: SessionDep) -> None:
    """Nouveau mot de passe. Ferme toutes les sessions du compte et rend
    inutilisables ses autres liens de reinitialisation."""
    invalid = HTTPException(status.HTTP_404_NOT_FOUND, "Lien invalide ou expire")
    reset = accounts.find_valid_password_reset(session, body.token)
    user = session.get(User, reset.user_id) if reset else None
    if user is None or not user.is_active:
        raise invalid
    assert user.id is not None  # noqa: S101 - affine le type pour mypy, jamais faux
    new_hash = hash_password(body.password)
    # Le meme lien, ouvert deux fois en meme temps, ne sert qu'une fois : le premier change le
    # mot de passe, et le second le voit ici.
    if not accounts.lock_unchanged(session, user):
        raise invalid
    user.password_hash = new_hash
    session.add(user)
    accounts.close_password_resets(session, user.id)
    accounts.close_all_sessions(session, user.id)
    audit.record(session, "password_reset", user.id)
    session.commit()

"""Comptes : invitations, sessions et reinitialisation du mot de passe.

Chaque jeton est aleatoire (256 bits) et n'est stocke que sous forme
d'empreinte HMAC. Les fonctions n'appellent pas commit : l'appelant valide la
transaction, comme pour le journal d'actions.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete
from sqlmodel import Session, col, select

from app.core.config import get_settings
from app.core.security import new_token, token_hash
from app.models import Invitation, PasswordReset, User, UserSession

# Une session active n'est prolongee qu'une fois par heure : pas une ecriture
# en base a chaque requete.
SESSION_TOUCH = timedelta(hours=1)


def _now() -> datetime:
    return datetime.now(UTC)


def _utc(ts: datetime) -> datetime:
    """SQLite (tests) rend des dates naives : elles sont en UTC."""
    return ts if ts.tzinfo else ts.replace(tzinfo=UTC)


def normalize_email(email: str) -> str:
    return email.strip().lower()


def find_user(session: Session, email: str) -> User | None:
    return session.exec(select(User).where(User.email == normalize_email(email))).first()


def link(path: str, token: str) -> str:
    """Lien vers le front. Le jeton est dans le fragment (#) : le navigateur ne
    l'envoie jamais au serveur, il n'apparait donc dans aucun journal HTTP."""
    return f"{get_settings().APP_URL.rstrip('/')}/{path}#{token}"


# ---------------------------------------------------------------- invitations
def create_invitation(
    session: Session, email: str, created_by: int | None, is_admin: bool = False
) -> tuple[Invitation, str]:
    token = new_token()
    invitation = Invitation(
        email=normalize_email(email),
        token_hash=token_hash(token),
        is_admin=is_admin,
        created_by=created_by,
        expires_at=_now() + timedelta(days=get_settings().INVITATION_DAYS),
    )
    session.add(invitation)
    return invitation, token


def invitation_status(invitation: Invitation) -> str:
    if invitation.used_at is not None:
        return "utilisee"
    if invitation.revoked_at is not None:
        return "revoquee"
    if _utc(invitation.expires_at) <= _now():
        return "expiree"
    return "en_attente"


def valid_invitation(session: Session, token: str) -> Invitation | None:
    """L'invitation de ce jeton si elle est encore utilisable, sinon None."""
    invitation = session.exec(
        select(Invitation).where(Invitation.token_hash == token_hash(token))
    ).first()
    if invitation is None or invitation_status(invitation) != "en_attente":
        return None
    return invitation


# ---------------------------------------------------------------- sessions
def open_session(session: Session, user: User) -> str:
    assert user.id is not None
    token, now = new_token(), _now()
    session.add(
        UserSession(
            token_hash=token_hash(token),
            user_id=user.id,
            created_at=now,
            last_seen_at=now,
            expires_at=now + timedelta(days=get_settings().SESSION_IDLE_DAYS),
        )
    )
    return token


def resolve_session(session: Session, token: str) -> User | None:
    """L'utilisateur de cette session, ou None si elle est inconnue, expiree ou
    si le compte est desactive. Prolonge une session active (glissante, plafonnee
    a SESSION_MAX_DAYS depuis la connexion)."""
    user_session = session.get(UserSession, token_hash(token))
    now = _now()
    if user_session is None:
        return None
    if _utc(user_session.expires_at) <= now:
        session.delete(user_session)
        session.commit()
        return None
    if now - _utc(user_session.last_seen_at) >= SESSION_TOUCH:
        settings = get_settings()
        user_session.last_seen_at = now
        user_session.expires_at = min(
            _utc(user_session.created_at) + timedelta(days=settings.SESSION_MAX_DAYS),
            now + timedelta(days=settings.SESSION_IDLE_DAYS),
        )
        session.add(user_session)
        session.commit()
    user = session.get(User, user_session.user_id)
    return user if user is not None and user.is_active else None


def close_session(session: Session, token: str) -> None:
    user_session = session.get(UserSession, token_hash(token))
    if user_session is not None:
        session.delete(user_session)


def close_all_sessions(session: Session, user_id: int) -> None:
    session.execute(delete(UserSession).where(col(UserSession.user_id) == user_id))


# ---------------------------------------------------------------- reinitialisation
def create_password_reset(session: Session, user: User) -> tuple[PasswordReset, str]:
    assert user.id is not None
    token = new_token()
    reset = PasswordReset(
        token_hash=token_hash(token),
        user_id=user.id,
        expires_at=_now() + timedelta(minutes=get_settings().PASSWORD_RESET_MINUTES),
    )
    session.add(reset)
    return reset, token


def valid_password_reset(session: Session, token: str) -> PasswordReset | None:
    reset = session.get(PasswordReset, token_hash(token))
    if reset is None or reset.used_at is not None or _utc(reset.expires_at) <= _now():
        return None
    return reset

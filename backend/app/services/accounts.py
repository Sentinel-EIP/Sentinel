"""Comptes : invitations, sessions et reinitialisation du mot de passe.

Chaque jeton est aleatoire (256 bits) et n'est stocke que sous forme
d'empreinte HMAC. Les fonctions n'appellent pas commit : l'appelant valide la
transaction, comme pour le journal d'actions. Seule exception, resolve_session
valide elle-meme la prolongation ou la suppression de la session : elle tourne
dans la dependance get_current_user, avant que la route n'ecrive quoi que ce soit.
"""

from datetime import timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, delete, func, update
from sqlmodel import Session, col, select

from app.core.config import get_settings
from app.core.security import new_token, token_hash
from app.models import Invitation, PasswordReset, User, UserSession
from app.models.base import as_utc, utcnow

# Une session active n'est prolongee qu'une fois par heure : pas une ecriture
# en base a chaque requete.
SESSION_TOUCH = timedelta(hours=1)
# Mot de passe oublie : au plus 3 liens par heure et par compte. Au-dela, rien
# ne part (meme reponse) : personne ne peut inonder une boite mail ni epuiser
# le quota du fournisseur SMTP avec l'email d'un testeur.
RESET_MAX_PER_HOUR = 3


def normalize_email(email: str) -> str:
    return email.strip().lower()


def find_user(session: Session, email: str) -> User | None:
    if "\x00" in email:  # refuse par PostgreSQL : ce n'est l'email de personne
        return None
    return session.exec(select(User).where(User.email == normalize_email(email))).first()


def lock_unchanged(session: Session, user: User) -> bool:
    """Reserve le compte jusqu'au commit. Faux si, depuis sa lecture, son mot de passe a
    change, ou s'il a ete desactive ou supprime.

    A appeler apres argon2, qui dure des dizaines de millisecondes : pendant ce temps, une
    autre requete a pu changer le mot de passe. Ecrire sans relire effacerait ce changement,
    ou ouvrirait une session avec l'ancien mot de passe. Meme verrou que le gilet
    (portfolio.lock_user) : il ne doit pas etre tenu pendant le calcul."""
    query = select(User.password_hash, User.is_active).where(User.id == user.id)
    row = session.exec(query.with_for_update(key_share=True)).first()
    return row is not None and row[0] == user.password_hash and row[1]


def still_exists(session: Session, user: User) -> bool:
    """Le compte existe encore, et existera jusqu'au commit (FOR KEY SHARE : n'attend que
    sa suppression)."""
    query = select(User.id).where(User.id == user.id)
    return session.exec(query.with_for_update(read=True, key_share=True)).first() is not None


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
        expires_at=utcnow() + timedelta(days=get_settings().INVITATION_DAYS),
    )
    session.add(invitation)
    return invitation, token


def invitation_status(invitation: Invitation) -> str:
    """pending, used, revoked ou expired."""
    if invitation.used_at is not None:
        return "used"
    if invitation.revoked_at is not None:
        return "revoked"
    if as_utc(invitation.expires_at) <= utcnow():
        return "expired"
    return "pending"


def find_invitation(session: Session, token: str, lock: bool = False) -> Invitation | None:
    """L'invitation de ce jeton, quel que soit son etat. `lock` : personne ne la revoque ni
    ne l'utilise avant le commit."""
    query = select(Invitation).where(Invitation.token_hash == token_hash(token))
    return session.exec(query.with_for_update() if lock else query).first()


def find_valid_invitation(session: Session, token: str) -> Invitation | None:
    """L'invitation de ce jeton si elle est encore utilisable, sinon None."""
    invitation = find_invitation(session, token)
    if invitation is None or invitation_status(invitation) != "pending":
        return None
    return invitation


# ---------------------------------------------------------------- sessions
def open_session(session: Session, user: User) -> str:
    assert user.id is not None  # noqa: S101 - affine le type pour mypy, jamais faux
    token, now = new_token(), utcnow()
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
    a SESSION_MAX_DAYS depuis la connexion).

    Une autre requete peut fermer la session entre sa lecture et sa prolongation
    (deconnexion, mot de passe change, compte desactive) ou la marquer expiree :
    elle compte alors comme fermee (None), sans erreur, et n'est pas prolongee."""
    user_session = session.get(UserSession, token_hash(token))
    now = utcnow()
    if user_session is None:
        return None
    user_id = user_session.user_id  # lu avant le commit, qui expire l'objet
    # Requetes ciblees sur le jeton plutot que sur l'objet charge : une session
    # deja supprimee ne compte aucune ligne, au lieu de lever StaleDataError
    # (prolongation) ou de faire avertir SQLAlchemy (suppression).
    this_session = col(UserSession.token_hash) == user_session.token_hash
    if as_utc(user_session.expires_at) <= now:
        session.execute(delete(UserSession).where(this_session))
        session.commit()
        return None
    if now - as_utc(user_session.last_seen_at) >= SESSION_TOUCH:
        settings = get_settings()
        expires_at = min(
            as_utc(user_session.created_at) + timedelta(days=settings.SESSION_MAX_DAYS),
            now + timedelta(days=settings.SESSION_IDLE_DAYS),
        )
        # Seulement si elle est encore valide : une session marquee expiree par
        # une autre requete depuis sa lecture (revocation) ne revit pas.
        still_valid = col(UserSession.expires_at) > now
        # synchronize_session=False : l'objet charge n'est pas recompare en Python
        # a la condition (dates sans fuseau sous SQLite, avec sous PostgreSQL :
        # TypeError) ; le commit qui suit l'expire de toute facon.
        touched = session.execute(
            update(UserSession)
            .where(this_session, still_valid)
            .values(last_seen_at=now, expires_at=expires_at)
            .execution_options(synchronize_session=False)
        )
        session.commit()
        # Un UPDATE rend un CursorResult (nombre de lignes), que le typage ignore.
        if cast(CursorResult[Any], touched).rowcount == 0:
            return None
    user = session.get(User, user_id)
    return user if user is not None and user.is_active else None


def close_session(session: Session, token: str) -> None:
    user_session = session.get(UserSession, token_hash(token))
    if user_session is not None:
        session.delete(user_session)


def close_all_sessions(session: Session, user_id: int) -> None:
    """Ferme toutes les sessions du compte."""
    session.execute(delete(UserSession).where(col(UserSession.user_id) == user_id))


# ---------------------------------------------------------------- comptes
def set_active(session: Session, user: User, active: bool) -> None:
    """Active ou desactive un compte. Desactive : ses sessions sont fermees, et
    resolve_session comme la connexion le refusent (flux /ws/prices compris,
    coupe a son controle suivant de la session)."""
    assert user.id is not None  # noqa: S101 - affine le type pour mypy, jamais faux
    user.is_active = active
    session.add(user)
    if not active:
        close_all_sessions(session, user.id)
        _revoke_admin_invitations(session, user.id)


def _revoke_admin_invitations(session: Session, user_id: int) -> None:
    """Un administrateur ecarte ne doit pas revenir par une invitation d'administrateur
    qu'il s'etait preparee. Celles des testeurs restent valables."""
    session.execute(
        update(Invitation)
        .where(
            col(Invitation.created_by) == user_id,
            col(Invitation.is_admin),
            col(Invitation.used_at).is_(None),
            col(Invitation.revoked_at).is_(None),
        )
        .values(revoked_at=utcnow())
    )


def delete_user(session: Session, user: User) -> None:
    """Supprime le compte et les invitations de son email. La base fait le
    reste : sessions et liens supprimes (CASCADE), journal d'actions et
    resultats d'analyse detaches du compte (SET NULL)."""
    assert user.id is not None  # noqa: S101 - affine le type pour mypy, jamais faux
    _revoke_admin_invitations(session, user.id)  # avant : la suppression en efface l'auteur
    session.execute(delete(Invitation).where(col(Invitation.email) == user.email))
    session.delete(user)


def purge_expired(session: Session) -> dict[str, int]:
    """Supprime les sessions et les liens de reinitialisation expires (utilises
    ou non : un lien vit PASSWORD_RESET_MINUTES). Le journal d'actions et les
    invitations sont gardes."""
    now = utcnow()
    sessions = session.execute(delete(UserSession).where(col(UserSession.expires_at) <= now))
    resets = session.execute(delete(PasswordReset).where(col(PasswordReset.expires_at) <= now))
    # Un DELETE rend un CursorResult (nombre de lignes), que le typage ignore.
    return {
        "sessions": cast(CursorResult[Any], sessions).rowcount,
        "password_resets": cast(CursorResult[Any], resets).rowcount,
    }


# ---------------------------------------------------------------- reinitialisation
def create_password_reset(session: Session, user: User) -> tuple[PasswordReset, str]:
    assert user.id is not None  # noqa: S101 - affine le type pour mypy, jamais faux
    token = new_token()
    reset = PasswordReset(
        token_hash=token_hash(token),
        user_id=user.id,
        expires_at=utcnow() + timedelta(minutes=get_settings().PASSWORD_RESET_MINUTES),
    )
    session.add(reset)
    return reset, token


def reset_limit_reached(session: Session, user_id: int) -> bool:
    """Vrai si le compte a deja recu RESET_MAX_PER_HOUR liens dans l'heure."""
    since = utcnow() - timedelta(hours=1)
    recent = session.exec(
        select(func.count())
        .select_from(PasswordReset)
        .where(PasswordReset.user_id == user_id, col(PasswordReset.created_at) > since)
    ).one()
    return recent >= RESET_MAX_PER_HOUR


def close_password_resets(session: Session, user_id: int) -> None:
    """Rend inutilisables tous les liens en attente du compte : un ancien lien
    reste dans une boite mail apres un changement de mot de passe."""
    session.execute(
        update(PasswordReset)
        .where(col(PasswordReset.user_id) == user_id, col(PasswordReset.used_at).is_(None))
        .values(used_at=utcnow())
    )


def find_valid_password_reset(session: Session, token: str) -> PasswordReset | None:
    reset = session.get(PasswordReset, token_hash(token))
    if reset is None or reset.used_at is not None or as_utc(reset.expires_at) <= utcnow():
        return None
    return reset

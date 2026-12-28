"""Administration de la beta : invitations et comptes (role admin).

Une invitation renvoie toujours son lien, que l'email soit parti ou non : si
l'envoi echoue (quota, panne, SMTP non configure), l'admin le transmet lui-meme.
L'email part donc pendant la requete (et non en tache de fond, comme le mot de
passe oublie) : la reponse dit s'il est parti (email_sent).
"""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlmodel import col, select

from app.api.deps import CurrentAdmin, RowId, SessionDep
from app.api.routes.auth import Email
from app.core.config import get_settings
from app.models import Invitation, User
from app.services import accounts, audit, email

router = APIRouter(prefix="/admin", tags=["admin"])


class InvitationIn(BaseModel):
    email: Email
    is_admin: bool = False


class InvitationOut(BaseModel):
    id: int
    email: str
    is_admin: bool
    status: str  # pending, used, expired, revoked
    created_at: datetime
    expires_at: datetime


class InvitationCreated(InvitationOut):
    link: str
    email_sent: bool


class UserOut(BaseModel):
    id: int
    email: str
    is_admin: bool
    is_active: bool
    created_at: datetime
    # Suivi de la beta (journal d'actions) : qui teste, qui a decroche.
    last_login_at: datetime | None
    analyses_7d: int


class ResetLink(BaseModel):
    link: str
    expires_at: datetime


def _out(invitation: Invitation) -> InvitationOut:
    return InvitationOut(
        **invitation.model_dump(include=set(InvitationOut.model_fields) - {"status"}),
        status=accounts.invitation_status(invitation),
    )


@router.post("/invitations", status_code=status.HTTP_201_CREATED, response_model=InvitationCreated)
def invite(body: InvitationIn, admin: CurrentAdmin, session: SessionDep) -> InvitationCreated:
    if accounts.find_user(session, body.email):
        raise HTTPException(status.HTTP_409_CONFLICT, "Un compte existe deja pour cet email")
    invitation, token = accounts.create_invitation(session, body.email, admin.id, body.is_admin)
    session.flush()
    audit.record(session, "invitation_created", admin.id, invitation_id=invitation.id)
    session.commit()
    session.refresh(invitation)
    url = accounts.link("inscription", token)
    sent = email.send_invitation(invitation.email, url, get_settings().INVITATION_DAYS)
    return InvitationCreated(**_out(invitation).model_dump(), link=url, email_sent=sent)


@router.get("/invitations", response_model=list[InvitationOut])
def invitations(_: CurrentAdmin, session: SessionDep) -> list[InvitationOut]:
    query = select(Invitation).order_by(col(Invitation.created_at).desc())
    return [_out(i) for i in session.exec(query)]


@router.delete("/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke(invitation_id: RowId, admin: CurrentAdmin, session: SessionDep) -> None:
    # Verrou : le testeur est peut-etre en train de s'inscrire avec.
    invitation = session.get(Invitation, invitation_id, with_for_update=True)
    if invitation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation inconnue")
    if invitation.used_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Invitation deja utilisee")
    invitation.revoked_at = invitation.revoked_at or datetime.now(UTC)
    session.add(invitation)
    audit.record(session, "invitation_revoked", admin.id, invitation_id=invitation_id)
    session.commit()


@router.get("/users", response_model=list[UserOut])
def users(_: CurrentAdmin, session: SessionDep) -> list[UserOut]:
    """Comptes, avec leur derniere connexion et leurs analyses des 7 derniers jours."""
    logins = audit.last_logins(session)
    analyses = audit.counts_since(
        session, "volatility_analysis", datetime.now(UTC) - timedelta(days=7)
    )
    out = []
    for user in session.exec(select(User).order_by(col(User.created_at))):
        assert user.id is not None  # noqa: S101 - affine le type pour mypy, jamais faux
        out.append(
            UserOut(
                **user.model_dump(include={"id", "email", "is_admin", "is_active", "created_at"}),
                last_login_at=logins.get(user.id),
                analyses_7d=analyses.get(user.id, 0),
            )
        )
    return out


def _other_user(user_id: int, admin: User, session: SessionDep) -> User:
    """Le compte vise, jamais celui de l'admin : il ne peut ni se desactiver ni
    se supprimer lui-meme (il reste donc toujours au moins un admin actif).
    Reserve jusqu'au commit : une suppression au meme instant donne 404, pas 500."""
    user = session.get(User, user_id, with_for_update=True)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte inconnu")
    if user.id == admin.id:
        raise HTTPException(status.HTTP_409_CONFLICT, "Impossible sur son propre compte")
    return user


@router.post("/users/{user_id}/deactivate", status_code=status.HTTP_204_NO_CONTENT)
def deactivate(user_id: RowId, admin: CurrentAdmin, session: SessionDep) -> None:
    """Coupe l'acces tout de suite : sessions fermees, connexion refusee."""
    user = _other_user(user_id, admin, session)
    accounts.set_active(session, user, False)
    audit.record(session, "user_deactivated", admin.id, target_user_id=user_id)
    session.commit()


@router.post("/users/{user_id}/reactivate", status_code=status.HTTP_204_NO_CONTENT)
def reactivate(user_id: RowId, admin: CurrentAdmin, session: SessionDep) -> None:
    user = _other_user(user_id, admin, session)
    accounts.set_active(session, user, True)
    audit.record(session, "user_reactivated", admin.id, target_user_id=user_id)
    session.commit()


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(user_id: RowId, admin: CurrentAdmin, session: SessionDep) -> None:
    """Suppression definitive (demande d'effacement, testeur exclu), avec les
    invitations de son email. Le journal garde l'action, sans l'email."""
    user = _other_user(user_id, admin, session)
    accounts.delete_user(session, user)
    audit.record(session, "user_deleted", admin.id, target_user_id=user_id)
    session.commit()


@router.post("/users/{user_id}/password-reset", response_model=ResetLink)
def reset_link(user_id: RowId, admin: CurrentAdmin, session: SessionDep) -> ResetLink:
    """Lien de reinitialisation a transmettre soi-meme, quand l'email ne passe pas."""
    user = session.get(User, user_id, with_for_update={"key_share": True})
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte inconnu")
    reset, token = accounts.create_password_reset(session, user)
    audit.record(session, "password_reset_link_created", admin.id, target_user_id=user_id)
    # Aussi au journal du titulaire (/users/me/activity) : il doit pouvoir voir
    # qu'un lien permettant de changer son mot de passe a ete remis a quelqu'un.
    audit.record(session, "password_reset_link_received", user_id, by_admin_id=admin.id)
    session.commit()
    return ResetLink(link=accounts.link("mot-de-passe", token), expires_at=reset.expires_at)

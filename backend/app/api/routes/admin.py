"""Administration de la beta : invitations et comptes (role admin).

Une invitation renvoie toujours son lien, que l'email soit parti ou non : si
l'envoi echoue (quota, panne, SMTP non configure), l'admin le transmet lui-meme.
"""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlmodel import col, select

from app.api.deps import CurrentAdmin, SessionDep
from app.api.routes.auth import Email
from app.core.config import get_settings
from app.models import Invitation, User
from app.services import accounts, audit, email

router = APIRouter(prefix="/admin", tags=["admin"])


class InvitationIn(BaseModel):
    email: str = Email
    is_admin: bool = False


class InvitationOut(BaseModel):
    id: int
    email: str
    is_admin: bool
    status: str  # en_attente, utilisee, expiree, revoquee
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
    sent = email.invitation(invitation.email, url, get_settings().INVITATION_DAYS)
    return InvitationCreated(**_out(invitation).model_dump(), link=url, email_sent=sent)


@router.get("/invitations", response_model=list[InvitationOut])
def invitations(_: CurrentAdmin, session: SessionDep) -> list[InvitationOut]:
    query = select(Invitation).order_by(col(Invitation.created_at).desc())
    return [_out(i) for i in session.exec(query)]


@router.delete("/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke(invitation_id: int, admin: CurrentAdmin, session: SessionDep) -> None:
    invitation = session.get(Invitation, invitation_id)
    if invitation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation inconnue")
    if invitation.used_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Invitation deja utilisee")
    invitation.revoked_at = invitation.revoked_at or datetime.now(UTC)
    session.add(invitation)
    audit.record(session, "invitation_revoked", admin.id, invitation_id=invitation_id)
    session.commit()


@router.get("/users", response_model=list[UserOut])
def users(_: CurrentAdmin, session: SessionDep) -> list[User]:
    return list(session.exec(select(User).order_by(col(User.created_at))))


@router.post("/users/{user_id}/password-reset", response_model=ResetLink)
def reset_link(user_id: int, admin: CurrentAdmin, session: SessionDep) -> ResetLink:
    """Lien de reinitialisation a transmettre soi-meme, quand l'email ne passe pas."""
    user = session.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte inconnu")
    reset, token = accounts.create_password_reset(session, user)
    audit.record(session, "password_reset_link_created", admin.id, target_user_id=user_id)
    session.commit()
    return ResetLink(link=accounts.link("mot-de-passe", token), expires_at=reset.expires_at)

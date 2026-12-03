"""Comptes : utilisateurs, invitations, sessions et reinitialisations.

Les jetons (invitation, session, reinitialisation) ne sont jamais stockes :
seulement leur empreinte HMAC (app.core.security.token_hash). Une copie de la
base ne donne donc aucun jeton utilisable.
"""

from datetime import datetime

from sqlalchemy import Column, DateTime
from sqlmodel import Field, SQLModel

from app.models.base import utcnow


def _ts(nullable: bool = False) -> Column:  # type: ignore[type-arg]
    return Column(DateTime(timezone=True), nullable=nullable)


class User(SQLModel, table=True):
    __tablename__ = "users"

    id: int | None = Field(default=None, primary_key=True)
    # Identifiant de connexion, toujours en minuscules.
    email: str = Field(max_length=254, unique=True, index=True)
    # Hash argon2 (app.core.security), jamais le mot de passe.
    password_hash: str = Field(max_length=255)
    is_active: bool = Field(default=True)
    # Peut inviter des testeurs et generer un lien de reinitialisation.
    is_admin: bool = Field(default=False)
    created_at: datetime = Field(default_factory=utcnow, sa_column=_ts())


class Invitation(SQLModel, table=True):
    """Seule facon de creer un compte pendant la beta. Usage unique."""

    __tablename__ = "invitations"

    id: int | None = Field(default=None, primary_key=True)
    email: str = Field(max_length=254, index=True)
    token_hash: str = Field(max_length=64, unique=True, index=True)
    is_admin: bool = Field(default=False)
    created_by: int | None = Field(default=None, foreign_key="users.id", ondelete="SET NULL")
    created_at: datetime = Field(default_factory=utcnow, sa_column=_ts())
    expires_at: datetime = Field(sa_column=_ts())
    used_at: datetime | None = Field(default=None, sa_column=_ts(nullable=True))
    revoked_at: datetime | None = Field(default=None, sa_column=_ts(nullable=True))


class UserSession(SQLModel, table=True):
    """Session ouverte par une connexion ; son jeton vit dans un cookie httpOnly."""

    __tablename__ = "user_sessions"

    token_hash: str = Field(max_length=64, primary_key=True)
    user_id: int = Field(foreign_key="users.id", ondelete="CASCADE", index=True)
    created_at: datetime = Field(default_factory=utcnow, sa_column=_ts())
    last_seen_at: datetime = Field(default_factory=utcnow, sa_column=_ts())
    expires_at: datetime = Field(sa_column=_ts())


class PasswordReset(SQLModel, table=True):
    """Lien de reinitialisation du mot de passe. Usage unique, duree courte."""

    __tablename__ = "password_resets"

    token_hash: str = Field(max_length=64, primary_key=True)
    user_id: int = Field(foreign_key="users.id", ondelete="CASCADE", index=True)
    created_at: datetime = Field(default_factory=utcnow, sa_column=_ts())
    expires_at: datetime = Field(sa_column=_ts())
    used_at: datetime | None = Field(default=None, sa_column=_ts(nullable=True))

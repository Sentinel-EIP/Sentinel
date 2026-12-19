"""Comptes de la beta : connexion par email, role admin, invitations, sessions
et reinitialisation du mot de passe (#210).

Les comptes existants (dev uniquement) gardent leur ancien nom d'utilisateur
comme identifiant de connexion, en minuscules.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.drop_index("ix_users_username", table_name="users")
    op.alter_column(
        "users", "username", new_column_name="email", type_=sa.String(254), existing_nullable=False
    )
    op.execute("UPDATE users SET email = lower(email)")
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.add_column(
        "users", sa.Column("is_admin", sa.Boolean, nullable=False, server_default=sa.false())
    )
    op.alter_column("users", "is_admin", server_default=None)

    op.create_table(
        "invitations",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("is_admin", sa.Boolean, nullable=False),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("used_at", TS),
        sa.Column("revoked_at", TS),
    )
    op.create_index("ix_invitations_email", "invitations", ["email"])
    op.create_index("ix_invitations_token_hash", "invitations", ["token_hash"], unique=True)

    op.create_table(
        "user_sessions",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer,
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("last_seen_at", TS, nullable=False),
        sa.Column("expires_at", TS, nullable=False),
    )
    op.create_index("ix_user_sessions_user_id", "user_sessions", ["user_id"])

    op.create_table(
        "password_resets",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer,
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("used_at", TS),
    )
    op.create_index("ix_password_resets_user_id", "password_resets", ["user_id"])


def downgrade() -> None:
    op.drop_table("password_resets")
    op.drop_table("user_sessions")
    op.drop_table("invitations")
    op.drop_column("users", "is_admin")
    op.drop_index("ix_users_email", table_name="users")
    # La colonne garde sa longueur de 254 : la ramener a 64 echouerait (ou
    # tronquerait) sur tout email plus long, et la revision 0002 accepte une
    # colonne plus large. Les emails restent en minuscules (lower() est sans retour).
    op.alter_column("users", "email", new_column_name="username", existing_nullable=False)
    op.create_index("ix_users_username", "users", ["username"], unique=True)

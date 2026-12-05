"""Commandes d'administration, dans le conteneur api :

    python -m app.cli inviter <email> [--admin]
    python -m app.cli desactiver <email>
    python -m app.cli reactiver <email>

inviter affiche le lien d'invitation (et l'envoie par email si SMTP est
configure). Sert notamment a creer les premiers admins, avant qu'un admin
puisse inviter depuis l'application.

desactiver coupe l'acces d'un compte tout de suite (sessions fermees, connexion
refusee) ; reactiver le lui rend. Les memes actions existent pour les admins
dans l'application (/admin/users/{id}/deactivate et /reactivate).
"""

import argparse

from sqlmodel import Session

from app.core.config import get_settings
from app.db.session import engine
from app.services import accounts, audit, email


def inviter(address: str, is_admin: bool) -> str:
    with Session(engine) as session:
        if accounts.find_user(session, address):
            raise SystemExit(f"Un compte existe deja pour {address}")
        invitation, token = accounts.create_invitation(session, address, None, is_admin)
        session.flush()
        audit.record(session, "invitation_created", None, invitation_id=invitation.id, cli=True)
        session.commit()
        url = accounts.link("inscription", token)
        sent = email.invitation(invitation.email, url, get_settings().INVITATION_DAYS)
    role = "admin" if is_admin else "testeur"
    print(f"Invitation {role} pour {invitation.email}, email {'envoye' if sent else 'non envoye'}")
    print(url)
    return url


def activer(address: str, active: bool) -> None:
    with Session(engine) as session:
        user = accounts.find_user(session, address)
        if user is None:
            raise SystemExit(f"Aucun compte pour {address}")
        accounts.set_active(session, user, active)
        action = "user_reactivated" if active else "user_deactivated"
        audit.record(session, action, None, target_user_id=user.id, cli=True)
        session.commit()
        print(f"Compte {user.email} {'reactive' if active else 'desactive'}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    invite = commands.add_parser("inviter", help="cree une invitation et affiche son lien")
    invite.add_argument("email")
    invite.add_argument("--admin", action="store_true", help="le compte sera administrateur")
    disable = commands.add_parser("desactiver", help="coupe l'acces d'un compte")
    disable.add_argument("email")
    enable = commands.add_parser("reactiver", help="rend l'acces a un compte desactive")
    enable.add_argument("email")
    args = parser.parse_args(argv)
    if args.command == "inviter":
        inviter(args.email, args.admin)
    else:
        activer(args.email, args.command == "reactiver")


if __name__ == "__main__":
    main()

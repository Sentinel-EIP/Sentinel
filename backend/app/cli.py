"""Commandes d'administration, dans le conteneur api :

    python -m app.cli inviter <email> [--admin]

Affiche le lien d'invitation (et l'envoie par email si SMTP est configure).
Sert notamment a creer les premiers admins, avant qu'un admin puisse inviter
depuis l'application.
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


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    invite = commands.add_parser("inviter", help="cree une invitation et affiche son lien")
    invite.add_argument("email")
    invite.add_argument("--admin", action="store_true", help="le compte sera administrateur")
    args = parser.parse_args(argv)
    if args.command == "inviter":
        inviter(args.email, args.admin)


if __name__ == "__main__":
    main()
